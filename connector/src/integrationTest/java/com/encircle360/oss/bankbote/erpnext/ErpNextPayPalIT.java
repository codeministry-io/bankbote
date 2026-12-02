package com.encircle360.oss.bankbote.erpnext;

import static org.assertj.core.api.Assertions.assertThat;

import com.encircle360.oss.bankbote.delivery.AccountReport;
import com.encircle360.oss.bankbote.delivery.Delivery;
import com.encircle360.oss.bankbote.delivery.Route;
import com.encircle360.oss.bankbote.delivery.RunReport;
import com.encircle360.oss.bankbote.integration.ErpNextFixtures;
import com.encircle360.oss.bankbote.integration.ErpNextFixtures.ApiKey;
import com.encircle360.oss.bankbote.integration.ErpNextServer;
import com.encircle360.oss.bankbote.integration.FrappeAdmin;
import com.encircle360.oss.bankbote.integration.ServerLogOnFailure;
import com.encircle360.oss.bankbote.paypal.PayPalClient;
import com.encircle360.oss.bankbote.paypal.PayPalSource;
import com.encircle360.oss.bankbote.secret.Secret;
import com.encircle360.oss.bankbote.testing.FakePayPal;
import com.encircle360.oss.bankbote.tls.TlsContexts;
import java.io.IOException;
import java.io.UncheckedIOException;
import java.nio.file.Files;
import java.nio.file.Path;
import java.time.Clock;
import java.time.Duration;
import java.time.Instant;
import java.time.LocalDate;
import java.time.ZoneId;
import java.time.temporal.ChronoUnit;
import java.util.ArrayList;
import java.util.List;
import java.util.Map;
import java.util.Set;
import org.junit.jupiter.api.AfterAll;
import org.junit.jupiter.api.BeforeAll;
import org.junit.jupiter.api.Tag;
import org.junit.jupiter.api.Test;
import org.junit.jupiter.api.extension.RegisterExtension;
import org.junit.jupiter.api.io.TempDir;
import tools.jackson.databind.JsonNode;

/**
 * A PayPal business account through the stand-in PayPal into a real ERPNext 16: company Bank
 * Accounts without IBAN found by {@code bank_account_no}, gross and fee rows submitted in two
 * currencies, a ledger account of the wrong currency refused, and a second run that delivers
 * nothing; with the service user whose role has exactly the permissions of {@code
 * docs/operation.md}.
 */
@Tag("erpnext")
class ErpNextPayPalIT {

  static final String COMPANY = "Beispiel GmbH";
  static final String MERCHANT = FakePayPal.MERCHANT;
  static final String CLIENT_ID = "client-id-of-the-suite-T4";
  static final String CLIENT_SECRET = "client-secret-of-the-suite-J9";
  static final ZoneId BERLIN = ZoneId.of("Europe/Berlin");
  static final Clock CLOCK = Clock.system(BERLIN);
  static final Instant NOW = Instant.now().truncatedTo(ChronoUnit.SECONDS);

  @TempDir static Path dir;
  static ErpNextServer server;
  static FrappeAdmin admin;
  static ApiKey key;
  static FakePayPal paypal;
  static String eur;
  static String usd;
  static String gbp;

  @RegisterExtension
  static final ServerLogOnFailure LOG_ON_FAILURE = new ServerLogOnFailure(() -> server);

  @BeforeAll
  static void start() throws IOException {
    server = ErpNextServer.start(Files.createDirectory(dir.resolve("secrets")));
    admin = server.admin();
    ErpNextFixtures fixtures = new ErpNextFixtures(admin);
    fixtures.setUp(COMPANY, "BG");
    fixtures.bank("PayPal");
    eur =
        fixtures.bankAccountByNumber(
            COMPANY, "BG", "PayPal EUR", "PayPal", "PAYPAL:" + MERCHANT + ":EUR", "EUR");
    usd =
        fixtures.bankAccountByNumber(
            COMPANY,
            "BG",
            "PayPal USD",
            "PayPal",
            "paypal: " + MERCHANT.toLowerCase() + ":usd",
            "USD");
    gbp =
        fixtures.bankAccountByNumber(
            COMPANY, "BG", "PayPal GBP", "PayPal", "PAYPAL:" + MERCHANT + ":GBP", "EUR");
    key = fixtures.serviceUser("bankbote@example.com");
    paypal =
        new FakePayPal(Files.createDirectory(dir.resolve("paypal")), CLIENT_ID, CLIENT_SECRET)
            .balance("EUR", "0.00", "0.00", "0.00")
            .balance("USD", "0.00", "0.00", "0.00")
            .balance("GBP", "0.00", "0.00", "0.00");
    paypal
        .transaction("1AB34567CD890123E", NOW.minus(Duration.ofDays(3)).toString(), "119.00", "EUR")
        .fee("-3.79")
        .items(
            List.of(
                Map.of("item_name", "Example mug", "item_quantity", "2"),
                Map.of("item_name", "Example tea", "item_description", "Green, 100 g")));
    paypal
        .transaction("2AB34567CD890123E", NOW.minus(Duration.ofDays(2)).toString(), "-50.00", "EUR")
        .event("T1107")
        .fee("1.45");
    paypal
        .transaction("3AB34567CD890123E", NOW.minus(Duration.ofDays(2)).toString(), "20.00", "USD")
        .fee("-1.10");
    paypal.transaction(
        "4AB34567CD890123E", NOW.minus(Duration.ofDays(1)).toString(), "5.00", "GBP");
    FakePayPal.Row hold =
        paypal.hold("5AB34567CD890123E", NOW.minus(Duration.ofDays(3)).toString(), "-8.00", "USD");
    paypal.release("6AB34567CD890123E", NOW.minus(Duration.ofDays(2)).toString(), hold);
    paypal
        .transaction("7AB34567CD890123E", NOW.minus(Duration.ofDays(2)).toString(), "-8.00", "USD")
        .event("T0500");
  }

  @AfterAll
  static void stop() {
    if (paypal != null) {
      paypal.close();
    }
    if (server != null) {
      server.close();
    }
  }

  private static Secret secret(String name, String value) {
    try {
      return Secret.fromFile(Files.writeString(dir.resolve(name), value));
    } catch (IOException e) {
      throw new UncheckedIOException(e);
    }
  }

  private static Delivery delivery() {
    PayPalClient client =
        new PayPalClient(
            MERCHANT,
            paypal.server().uri(),
            secret("client-id", CLIENT_ID),
            secret("client-secret", CLIENT_SECRET),
            TlsContexts.trustingAuthorities(paypal.certificate()),
            Duration.ofSeconds(10),
            Duration.ofSeconds(30),
            Duration.ZERO,
            Clock.systemUTC());
    ErpNextClient erp =
        new ErpNextClient(
            "company-a",
            server.url(),
            secret("api-key", key.key()),
            secret("api-secret", key.secret()),
            TlsContexts.system(),
            Duration.ofSeconds(10),
            Duration.ofSeconds(120));
    return new Delivery(
        List.of(
            new Delivery.Source(
                "paypal-AB…MN",
                new PayPalSource(
                    client,
                    MERCHANT,
                    Set.of("EUR", "USD", "GBP"),
                    BERLIN,
                    CLOCK,
                    PayPalSource.BalanceCheck.REPORT))),
        List.of(
            new Route(PayPalSource.key(MERCHANT, "EUR"), "company-a"),
            new Route(PayPalSource.key(MERCHANT, "USD"), "company-a"),
            new Route(PayPalSource.key(MERCHANT, "GBP"), "company-a")),
        List.of(erp),
        CLOCK);
  }

  private static List<JsonNode> transactions(String bankAccount) {
    List<JsonNode> rows = new ArrayList<>();
    admin
        .call(
            "frappe.client.get_list",
            Map.of(
                "doctype",
                "Bank Transaction",
                "filters",
                Map.of("bank_account", bankAccount),
                "fields",
                List.of(
                    "name",
                    "docstatus",
                    "date",
                    "currency",
                    "deposit",
                    "withdrawal",
                    "description",
                    "reference_number",
                    "transaction_type",
                    "transaction_id",
                    "bank_party_name",
                    "bank_party_iban",
                    "bank_party_account_number",
                    "company"),
                "order_by",
                "transaction_type asc"))
        .forEach(rows::add);
    return rows;
  }

  private static AccountReport account(RunReport report, String currency) {
    return report.targets().getFirst().accounts().stream()
        .filter(account -> account.account().equals("PAYPAL:AB…MN:" + currency))
        .findFirst()
        .orElseThrow();
  }

  @Test
  void deliversGrossAndFeeRowsInTwoCurrenciesOnceAndRefusesALedgerOfAnotherCurrency() {
    LocalDate from = LocalDate.now(CLOCK).minusDays(14);

    RunReport first = delivery().run(from);
    RunReport second = delivery().run(from);

    assertThat(account(first, "EUR").delivered()).isEqualTo(4);
    assertThat(account(first, "USD").delivered()).isEqualTo(3);
    assertThat(account(first, "USD").details().holds()).isEqualTo(1);
    assertThat(account(first, "USD").details().releases()).isEqualTo(1);
    assertThat(account(first, "GBP").delivered()).isZero();
    assertThat(account(first, "GBP").failed()).isEqualTo(1);
    assertThat(account(first, "GBP").error())
        .startsWith("ERPNext company-a rejected the request (HTTP 417");
    assertThat(account(second, "EUR").existing()).isEqualTo(4);
    assertThat(account(second, "USD").existing()).isEqualTo(3);
    assertThat(account(second, "EUR").delivered()).isZero();

    List<JsonNode> inEur = transactions(eur);
    assertThat(inEur).hasSize(4);
    assertThat(inEur)
        .allSatisfy(row -> {
          assertThat(row.path("docstatus").asInt()).isEqualTo(1);
          assertThat(row.path("currency").asString()).isEqualTo("EUR");
          assertThat(row.path("company").asString()).isEqualTo(COMPANY);
          assertThat(row.path("bank_party_iban").asString("")).isEmpty();
        });
    JsonNode gross = inEur.get(0);
    JsonNode fee = inEur.get(1);
    JsonNode refund = inEur.get(2);
    JsonNode refundedFee = inEur.get(3);
    assertThat(gross.path("transaction_type").asString()).isEqualTo("T0006");
    assertThat(gross.path("deposit").decimalValue()).isEqualByComparingTo("119.00");
    assertThat(gross.path("withdrawal").decimalValue()).isZero();
    assertThat(gross.path("date").asString())
        .isEqualTo(LocalDate.ofInstant(NOW.minus(Duration.ofDays(3)), BERLIN).toString());
    assertThat(gross.path("reference_number").asString()).isEqualTo("1AB34567CD890123E");
    assertThat(gross.path("bank_party_name").asString())
        .isEqualTo("Erika Example-1AB34567CD890123E");
    assertThat(gross.path("bank_party_account_number").asString()).isEqualTo("PAYERD890123E");
    assertThat(gross.path("description").asString())
        .isEqualTo(
            String.join(
                "\n",
                "Express Checkout payment (credit, money in)",
                "Example order 1AB34567CD890123E",
                "Example note 1AB34567CD890123E",
                "Item: 2 x Example mug",
                "Item: Example tea - Green, 100 g",
                "E-mail: buyer-1ab34567cd890123e@example.com",
                "Invoice: INV-1AB34567CD890123E",
                "Custom: custom-1AB34567CD890123E",
                "PayPal reference TXN REF1AB34567CD890123E",
                "PayPal 1AB34567CD890123E"));
    assertThat(gross.path("transaction_id").asString()).matches("b1-p-[0-9a-f]{32}-1");
    assertThat(fee.path("transaction_type").asString()).isEqualTo("T0006-fee");
    assertThat(fee.path("withdrawal").decimalValue()).isEqualByComparingTo("3.79");
    assertThat(fee.path("description").asString())
        .isEqualTo(
            "Express Checkout payment\nPayPal reference TXN REF1AB34567CD890123E\n"
                + "PayPal fee 1AB34567CD890123E");
    assertThat(fee.path("reference_number").asString()).isEqualTo("1AB34567CD890123E");
    assertThat(fee.path("bank_party_account_number").asString("")).isEmpty();
    assertThat(refund.path("transaction_type").asString()).isEqualTo("T1107");
    assertThat(refund.path("withdrawal").decimalValue()).isEqualByComparingTo("50.00");
    assertThat(refundedFee.path("transaction_type").asString()).isEqualTo("T1107-fee");
    assertThat(refundedFee.path("deposit").decimalValue()).isEqualByComparingTo("1.45");

    List<JsonNode> inUsd = transactions(usd);
    assertThat(inUsd).hasSize(3);
    assertThat(inUsd)
        .allSatisfy(row -> {
          assertThat(row.path("docstatus").asInt()).isEqualTo(1);
          assertThat(row.path("currency").asString()).isEqualTo("USD");
        });
    assertThat(inUsd.get(0).path("deposit").decimalValue()).isEqualByComparingTo("20.00");
    assertThat(inUsd.get(1).path("withdrawal").decimalValue()).isEqualByComparingTo("1.10");
    assertThat(inUsd.get(2).path("transaction_type").asString()).isEqualTo("T0500");
    assertThat(inUsd.get(2).path("withdrawal").decimalValue()).isEqualByComparingTo("8.00");
    assertThat(transactions(gbp)).isEmpty();
  }
}
