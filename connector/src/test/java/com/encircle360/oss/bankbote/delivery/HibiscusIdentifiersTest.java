package com.encircle360.oss.bankbote.delivery;

import static org.assertj.core.api.Assertions.assertThat;

import com.encircle360.oss.bankbote.account.AccountNumber;
import com.encircle360.oss.bankbote.account.Iban;
import com.encircle360.oss.bankbote.erpnext.ErpNextClient;
import com.encircle360.oss.bankbote.hibiscus.HibiscusClient;
import com.encircle360.oss.bankbote.hibiscus.HibiscusSource;
import com.encircle360.oss.bankbote.secret.Secret;
import com.encircle360.oss.bankbote.testing.FakeErpNext;
import com.encircle360.oss.bankbote.testing.FakeHibiscus;
import com.encircle360.oss.bankbote.tls.TlsContexts;
import java.nio.file.Files;
import java.nio.file.Path;
import java.time.Clock;
import java.time.Duration;
import java.time.Instant;
import java.time.LocalDate;
import java.time.ZoneId;
import java.util.List;
import org.junit.jupiter.api.Test;
import org.junit.jupiter.api.io.TempDir;

/**
 * The identifiers that reach ERPNext for the accounts of Hibiscus Server, as literal values from
 * the answer of the server to the document in ERPNext. ERPNext already holds transactions with such
 * identifiers: a change to one of these values would deliver every transaction of the window a
 * second time.
 */
class HibiscusIdentifiersTest {

  private static final String A1 = "DE17123456780000000001";
  private static final String CARD = "9999123456780001";
  private static final Clock CLOCK =
      Clock.fixed(Instant.parse("2026-11-27T09:00:00Z"), ZoneId.of("Europe/Berlin"));
  private static final Duration FIVE = Duration.ofSeconds(5);

  @TempDir Path dir;

  private Secret secret(String name, String value) throws Exception {
    return Secret.fromFile(Files.writeString(dir.resolve(name), value));
  }

  @Test
  void theIdentifiersOfAnAccountWithIbanAndOfOneKnownByItsNumberStayAsDelivered() throws Exception {
    try (FakeHibiscus hibiscus =
            new FakeHibiscus(dir, "master-password")
                .account("1", A1)
                .accountWithNumber("2", CARD)
                .booked("1", "101", "2026-11-20", "-1234.5")
                .bookedWithBankId("1", "102", "2026-11-21", "20.0", "TX-2026-0001")
                .cardPayment("2", "201", "2026-11-21", "2026-11-23", "-42.9", "Beispielmarkt")
                .cardPayment("2", "202", "2026-11-21", "2026-11-23", "-42.9", "Beispielmarkt");
        FakeErpNext erp =
            new FakeErpNext("key-a", "secret-a")
                .bankAccount("Main - A", A1, true)
                .bankAccountNo("Card - A", CARD, true)) {
      HibiscusSource source =
          new HibiscusSource(
              new HibiscusClient(
                  hibiscus.server().uri(),
                  "admin",
                  secret("master", "master-password"),
                  TlsContexts.pinned(hibiscus.certificate()),
                  FIVE,
                  FIVE),
              CLOCK);
      ErpNextClient target =
          new ErpNextClient(
              "company-a",
              erp.server().uri(),
              secret("key", "key-a"),
              secret("secret", "secret-a"),
              TlsContexts.system(),
              FIVE,
              FIVE);
      Delivery delivery =
          new Delivery(
              List.of(new Delivery.Source("hibiscus", source)),
              List.of(
                  new Route(Iban.parse(A1), "company-a"),
                  new Route(AccountNumber.parse(CARD), "company-a")),
              List.of(target),
              CLOCK,
              null);

      RunReport first = delivery.run(LocalDate.of(2026, 11, 13));

      assertThat(ids(erp, "Main - A"))
          .containsExactlyInAnyOrder(
              "b1-c-c7cfd79edb960fc6f97eb2b5f15fdfce-1", "b1-r-f17fffd7cfb976133fdd35a906f66d95-1");
      assertThat(ids(erp, "Card - A"))
          .containsExactlyInAnyOrder(
              "b1-c-120da3884f9e97f9c80349f38d07decd-1", "b1-c-120da3884f9e97f9c80349f38d07decd-2");
      assertThat(first.targets().getFirst().accounts())
          .extracting(AccountReport::account)
          .containsExactly("DE17…0001", "99…01");

      RunReport second = delivery.run(LocalDate.of(2026, 11, 13));

      assertThat(second.targets().getFirst().accounts())
          .allSatisfy(account -> {
            assertThat(account.delivered()).isZero();
            assertThat(account.existing()).isEqualTo(2);
          });
      assertThat(erp.transactions()).hasSize(4);
    }
  }

  private static List<String> ids(FakeErpNext erp, String bankAccount) {
    return erp.transactions().stream()
        .filter(doc -> doc.get("bank_account").asString().equals(bankAccount))
        .map(doc -> doc.get("transaction_id").asString())
        .toList();
  }
}
