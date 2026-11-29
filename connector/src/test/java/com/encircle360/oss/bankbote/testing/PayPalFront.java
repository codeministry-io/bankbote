package com.encircle360.oss.bankbote.testing;

import com.encircle360.oss.bankbote.testing.FakeHttpServer.Request;
import com.encircle360.oss.bankbote.testing.FakeHttpServer.Response;
import java.net.URI;
import java.nio.charset.StandardCharsets;
import java.nio.file.Path;
import java.util.Base64;
import java.util.Map;
import java.util.concurrent.ConcurrentHashMap;
import tools.jackson.databind.json.JsonMapper;

/**
 * One address over HTTPS for several stand-in PayPal accounts, as PayPal serves every merchant at
 * one host: a token request goes to the account whose client id it carries, every other request to
 * the account that issued its token. Unknown credentials and tokens get PayPal's refusals.
 */
public final class PayPalFront implements AutoCloseable {

  private static final JsonMapper JSON = JsonMapper.builder().build();

  private final TestCertificate certificate;
  private final FakeHttpServer server;
  private final Map<String, FakePayPal> byClientId = new ConcurrentHashMap<>();
  private final Map<String, FakePayPal> byToken = new ConcurrentHashMap<>();
  private volatile boolean unavailable;

  public PayPalFront(Path dir) {
    this.certificate = TestCertificate.create(dir, "paypal-front");
    this.server = FakeHttpServer.https(certificate.serverContext()).handler(this::handle);
  }

  /** Serves {@code paypal} to the app with this client id. */
  public PayPalFront account(String clientId, FakePayPal paypal) {
    byClientId.put(clientId, paypal);
    return this;
  }

  /** Answers every request with HTTP 503 while set, as PayPal does when it is down. */
  public PayPalFront unavailable(boolean value) {
    this.unavailable = value;
    return this;
  }

  public URI uri() {
    return server.uri();
  }

  public Path certificate() {
    return certificate.pem();
  }

  public FakeHttpServer server() {
    return server;
  }

  /** The account a request with a bearer token went to, or null for any other request. */
  public FakePayPal accountOf(Request request) {
    String authorization = request.header("Authorization");
    return authorization != null && authorization.startsWith("Bearer ")
        ? byToken.get(authorization.substring(7))
        : null;
  }

  private Response handle(Request request) throws Exception {
    if (unavailable) {
      return Response.json(
          503, "{\"name\":\"SERVICE_UNAVAILABLE\",\"message\":\"Service Unavailable.\"}");
    }
    String authorization = request.header("Authorization");
    if (request.uri().getPath().equals("/v1/oauth2/token")) {
      FakePayPal paypal = null;
      if (authorization != null && authorization.startsWith("Basic ")) {
        String credentials =
            new String(
                Base64.getDecoder().decode(authorization.substring(6)), StandardCharsets.UTF_8);
        paypal = byClientId.get(credentials.substring(0, Math.max(0, credentials.indexOf(':'))));
      }
      if (paypal == null) {
        return Response.json(
            401,
            "{\"error\":\"invalid_client\",\"error_description\":\"Client Authentication failed\"}");
      }
      Response response = paypal.handlerForTests().handle(request);
      if (response.status() == 200) {
        byToken.put(JSON.readTree(response.body()).path("access_token").asString(), paypal);
      }
      return response;
    }
    FakePayPal paypal =
        authorization != null && authorization.startsWith("Bearer ")
            ? byToken.get(authorization.substring(7))
            : null;
    if (paypal == null) {
      return Response.json(
          401,
          "{\"name\":\"AUTHENTICATION_FAILURE\",\"message\":\"Authentication failed due to missing"
              + " authorization header, or invalid authentication credentials.\"}");
    }
    return paypal.handlerForTests().handle(request);
  }

  @Override
  public void close() {
    server.close();
  }
}
