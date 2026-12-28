package com.encircle360.oss.bankbote.testing;

import com.encircle360.oss.bankbote.testing.FakeHttpServer.Request;
import com.encircle360.oss.bankbote.testing.FakeHttpServer.Response;
import java.net.URI;
import java.nio.file.Path;
import java.util.Map;
import java.util.concurrent.ConcurrentHashMap;

/**
 * One address over HTTPS for several stand-in Qonto organizations, as Qonto serves every
 * organization at one host: a request goes to the organization whose login its {@code
 * Authorization} header begins with, where the secret key is checked. An unknown login gets Qonto's
 * refusal.
 */
public final class QontoFront implements AutoCloseable {

  private final TestCertificate certificate;
  private final FakeHttpServer server;
  private final Map<String, FakeQonto> byLogin = new ConcurrentHashMap<>();

  public QontoFront(Path dir) {
    this.certificate = TestCertificate.create(dir, "qonto-front");
    this.server = FakeHttpServer.https(certificate.serverContext()).handler(this::handle);
  }

  /** Serves {@code qonto} to the API key with this login. */
  public QontoFront organization(String login, FakeQonto qonto) {
    byLogin.put(login, qonto);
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
    String authorization = request.header("Authorization");
    FakeQonto qonto =
        authorization == null
            ? null
            : byLogin.get(authorization.substring(0, Math.max(0, authorization.indexOf(':'))));
    if (qonto == null) {
      return Response.json(
          401,
          "{\"errors\":[{\"code\":\"authorization_token_invalid\",\"detail\":\"The provided"
              + " authorization token is invalid.\"}]}");
    }
    return qonto.handlerForTests().handle(request);
  }

  @Override
  public void close() {
    server.close();
  }
}
