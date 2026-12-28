package com.encircle360.oss.bankbote.testing;

import com.encircle360.oss.bankbote.testing.FakeHttpServer.Request;
import com.encircle360.oss.bankbote.testing.FakeHttpServer.Response;
import java.net.URI;
import java.nio.charset.StandardCharsets;
import java.nio.file.Path;
import java.util.Base64;
import java.util.Map;
import java.util.concurrent.ConcurrentHashMap;

/**
 * One address over HTTPS for several stand-in Stripe accounts, as Stripe serves every account at
 * one host: a request goes to the account whose key it carries. An unknown key gets Stripe's
 * refusal.
 */
public final class StripeFront implements AutoCloseable {

  private final TestCertificate certificate;
  private final FakeHttpServer server;
  private final Map<String, FakeStripe> byAuthorization = new ConcurrentHashMap<>();
  private volatile boolean unavailable;

  public StripeFront(Path dir) {
    this.certificate = TestCertificate.create(dir, "stripe-front");
    this.server = FakeHttpServer.https(certificate.serverContext()).handler(this::handle);
  }

  /** Serves {@code stripe} to requests with its key. */
  public StripeFront account(FakeStripe stripe) {
    byAuthorization.put(
        "Basic "
            + Base64.getEncoder()
                .encodeToString((stripe.apiKey() + ":").getBytes(StandardCharsets.UTF_8)),
        stripe);
    return this;
  }

  /** Answers every request with HTTP 503 while set, as Stripe does when it is down. */
  public StripeFront unavailable(boolean value) {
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

  private Response handle(Request request) throws Exception {
    if (unavailable) {
      return FakeStripe.error(503, "api_error", null);
    }
    FakeStripe stripe = byAuthorization.get(String.valueOf(request.header("Authorization")));
    return stripe == null
        ? FakeStripe.error(401, "invalid_request_error", null)
        : stripe.handlerForTests().handle(request);
  }

  @Override
  public void close() {
    server.close();
  }
}
