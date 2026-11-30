package com.encircle360.oss.bankbote.delivery;

import static org.assertj.core.api.Assertions.assertThat;
import static org.assertj.core.api.Assertions.assertThatThrownBy;

import com.encircle360.oss.bankbote.account.AccountNumber;
import com.encircle360.oss.bankbote.account.Iban;
import com.encircle360.oss.bankbote.source.SourceEntries.Unreadable;
import com.encircle360.oss.bankbote.source.SourceIdentity;
import com.encircle360.oss.bankbote.source.SourceTransaction;
import java.math.BigDecimal;
import java.time.LocalDate;
import java.util.ArrayList;
import java.util.List;
import java.util.stream.IntStream;
import org.junit.jupiter.api.Test;

class TransactionIdsTest {

  private static final Iban A1 = Iban.parse("DE17123456780000000001");
  private static final Iban A2 = Iban.parse("DE87123456780000000002");
  private static final String INVOICE = "Rechnung 2026-0042\nfür Müller & Söhne";

  private static SourceTransaction transaction(
      String id,
      String booking,
      String value,
      String amount,
      String counterparty,
      String purpose,
      String bankId) {
    return new SourceTransaction(
        id,
        LocalDate.parse(booking),
        value == null ? null : LocalDate.parse(value),
        new BigDecimal(amount),
        false,
        purpose,
        "Example Trading GmbH",
        counterparty,
        "SEPA transfer",
        "E2E-1",
        bankId);
  }

  private static SourceTransaction invoice(String id, String bankId) {
    return transaction(
        id, "2026-11-20", "2026-11-20", "-119.00", "DE87 1234 5678 0000 0000 02", INVOICE, bankId);
  }

  private static String key(SourceTransaction transaction) {
    return TransactionIds.key(A1, transaction);
  }

  private static List<String> ids(List<SourceTransaction> booked) {
    return TransactionIds.assign(A1, booked).transactionIds();
  }

  /** The vectors of the table in docs/architecture.md; both must stay identical. */
  @Test
  void derivesTheDocumentedVectors() {
    assertThat(TransactionIds.transactionId(A1, invoice("1", ""), 1))
        .isEqualTo("b1-c-e2a692a01368e5b6c192945bb8bcc12c-1");
    assertThat(TransactionIds.transactionId(A1, invoice("1", "NOTPROVIDED"), 1))
        .isEqualTo("b1-c-e2a692a01368e5b6c192945bb8bcc12c-1");
    assertThat(TransactionIds.transactionId(A1, invoice("1", "TX-2026-0001"), 1))
        .isEqualTo("b1-r-99684f9a4eb07a1404badb1bf21830fd-1");
    assertThat(
            TransactionIds.transactionId(
                A1,
                transaction("2", "2026-11-21", null, "-4.50", "", "Kartenzahlung Bäckerei", ""),
                2))
        .isEqualTo("b1-c-dabc3fbdda7aa130d25f753ffb4c3807-2");
    assertThat(
            TransactionIds.transactionId(
                A1,
                transaction("3", "2026-11-22", "2026-11-23", "1234.560", "", "Gutschrift", ""),
                1))
        .isEqualTo("b1-c-21c5d87925d386bbfb59abd480bc2a32-1");
  }

  @Test
  void hashesTheDocumentedCanonicalForm() {
    assertThat(
            TransactionIds.canonical(
                "c",
                A1.value(),
                "2026-11-20",
                "2026-11-20",
                "-119",
                TransactionIds.text("DE87 1234 5678 0000 0000 02"),
                TransactionIds.text(INVOICE)))
        .isEqualTo(
            "b1|c|DE17123456780000000001|2026-11-20|2026-11-20|-119|DE87123456780000000002"
                + "|RECHNUNG20260042FÜRMÜLLERSÖHNE");
  }

  @Test
  void anIdentifierIsShortAndCannotBeMistakenForOneOfAnEarlierVersion() {
    for (String bankId : List.of("", "TX-2026-0001")) {
      assertThat(TransactionIds.transactionId(A1, invoice("1", bankId), 12345))
          .matches("b1-[rc]-[0-9a-f]{32}-12345")
          .hasSizeLessThan(140)
          .doesNotContain(":");
    }
  }

  @Test
  void textKeepsOnlyLettersAndDigitsInUpperCaseAfterNfkc() {
    assertThat(TransactionIds.text(" Rechnung\r\n2026-0042,  für\tMüller & Söhne. "))
        .isEqualTo("RECHNUNG20260042FÜRMÜLLERSÖHNE");
    assertThat(TransactionIds.text("ﬁle Ｎｒ．１２ straße")).isEqualTo("FILENR12STRASSE");
    assertThat(TransactionIds.text("Müller")).isEqualTo(TransactionIds.text("Müller"));
    assertThat(TransactionIds.text(null)).isEmpty();
  }

  @Test
  void spacingCasePunctuationAndLineBreaksDoNotChangeTheKey() {
    String key = key(invoice("1", ""));

    assertThat(
            key(
                transaction(
                    "2",
                    "2026-11-20",
                    "2026-11-20",
                    "-119",
                    "de87123456780000000002",
                    "RECHNUNG 2026 0042 FÜR MÜLLER söhne",
                    "")))
        .isEqualTo(key);
    assertThat(
            key(
                transaction(
                    "3",
                    "2026-11-20",
                    "2026-11-20",
                    "-119.0000",
                    "DE87-1234-5678-0000-0000-02",
                    "Rechnung 2026/0042 für\nMüller\n& Söhne",
                    "")))
        .isEqualTo(key);
    assertThat(key(invoice("4", " tx-2026-0001 "))).isEqualTo(key(invoice("5", "TX 2026 0001")));
  }

  @Test
  void theScaleOfTheAmountDoesNotChangeTheKeyButItsValueAndSignDo() {
    assertThat(TransactionIds.amount(new BigDecimal("-119.00"))).isEqualTo("-119");
    assertThat(TransactionIds.amount(new BigDecimal("0.50"))).isEqualTo("0.5");
    assertThat(TransactionIds.amount(new BigDecimal("1234.56"))).isEqualTo("1234.56");
    assertThat(TransactionIds.amount(new BigDecimal("0.00"))).isEqualTo("0");
    assertThat(TransactionIds.amount(new BigDecimal("1.2E+3"))).isEqualTo("1200");
    assertThat(TransactionIds.amount(new BigDecimal("12345678.90"))).isEqualTo("12345678.9");
  }

  @Test
  void anotherIbanDateAmountCounterpartyPurposeOrBankIdGivesAnotherKey() {
    String content = key(invoice("1", ""));
    String reference = key(invoice("1", "TX-2026-0001"));

    assertThat(TransactionIds.key(A2, invoice("1", ""))).isNotEqualTo(content);
    assertThat(key(transaction("1", "2026-11-21", "2026-11-20", "-119", "DE87", INVOICE, "")))
        .isNotEqualTo(content);
    assertThat(key(transaction("1", "2026-11-20", "2026-11-21", "-119.00", "", INVOICE, "")))
        .isNotEqualTo(
            key(transaction("1", "2026-11-20", "2026-11-20", "-119.00", "", INVOICE, "")));
    assertThat(key(transaction("1", "2026-11-20", "2026-11-20", "119.00", "", INVOICE, "")))
        .isNotEqualTo(
            key(transaction("1", "2026-11-20", "2026-11-20", "-119.00", "", INVOICE, "")));
    assertThat(
            key(
                transaction(
                    "1",
                    "2026-11-20",
                    "2026-11-20",
                    "-119",
                    "DE87123456780000000003",
                    INVOICE,
                    "")))
        .isNotEqualTo(content);
    assertThat(
            key(
                transaction(
                    "1",
                    "2026-11-20",
                    "2026-11-20",
                    "-119",
                    "DE87123456780000000002",
                    "Rechnung 2026-0043",
                    "")))
        .isNotEqualTo(content);
    assertThat(TransactionIds.key(A2, invoice("1", "TX-2026-0001"))).isNotEqualTo(reference);
    assertThat(key(invoice("1", "TX-2026-0002"))).isNotEqualTo(reference);
    assertThat(key(transaction("1", "2026-11-21", null, "-119", "", "", "TX-2026-0001")))
        .isNotEqualTo(reference);
    assertThat(key(transaction("1", "2026-11-20", null, "-118", "", "", "TX-2026-0001")))
        .isNotEqualTo(reference);
  }

  @Test
  void theBankReferenceKeyIgnoresValueDateCounterpartyAndPurpose() {
    assertThat(key(transaction("9", "2026-11-20", "2026-11-25", "-119", "", "other", "TX-1")))
        .isEqualTo(key(invoice("1", "TX-1")))
        .startsWith("b1-r-");
  }

  @Test
  void placeholderAndBlankBankIdsFallBackToTheContentKey() {
    String content = key(invoice("1", ""));

    for (String placeholder :
        List.of(
            "NONREF",
            "nonref",
            "NOTPROVIDED",
            "NotProvided",
            "NOTAVAILABLE",
            "NOREF",
            " ",
            " NOTPROVIDED ",
            "--",
            "NOT PROVIDED")) {
      assertThat(key(invoice("1", placeholder))).as(placeholder).isEqualTo(content);
    }
    assertThat(key(invoice("1", null))).isEqualTo(content);
    assertThat(content).startsWith("b1-c-");
  }

  @Test
  void aMissingValueDateCountsAsTheBookingDate() {
    assertThat(key(transaction("1", "2026-11-20", null, "-119", "", INVOICE, "")))
        .isEqualTo(key(transaction("1", "2026-11-20", "2026-11-20", "-119", "", INVOICE, "")));
  }

  @Test
  void identicalTransactionsGetRunningNumbersInTheOrderOfTheirSourceIds() {
    String key = key(invoice("1", ""));

    assertThat(ids(List.of(invoice("12", ""), invoice("10", ""), invoice("11", ""))))
        .containsExactly(key + "-3", key + "-1", key + "-2");
  }

  @Test
  void runningNumbersFollowTheSourceIdsAsNumbersNotAsText() {
    String key = key(invoice("1", ""));

    assertThat(ids(List.of(invoice("10", ""), invoice("9", ""), invoice("0100", ""))))
        .containsExactly(key + "-2", key + "-1", key + "-3");
    assertThat(
            List.of("10", "9", "009", "100", "0").stream()
                .sorted(TransactionIds.SOURCE_ID_ORDER)
                .toList())
        .containsExactly("0", "009", "9", "10", "100");
  }

  @Test
  void eachKeyCountsOnItsOwn() {
    SourceTransaction card = transaction("5", "2026-11-21", null, "-4.50", "", "Karte", "");
    SourceTransaction sameCard = transaction("7", "2026-11-21", null, "-4.50", "", "Karte", "");

    List<String> ids =
        ids(List.of(invoice("4", ""), card, invoice("6", ""), sameCard, invoice("8", "TX")));

    assertThat(ids)
        .containsExactly(
            key(invoice("4", "")) + "-1",
            key(card) + "-1",
            key(invoice("4", "")) + "-2",
            key(card) + "-2",
            key(invoice("8", "TX")) + "-1");
  }

  @Test
  void aLaterArrivalOfTheSameDayGetsTheNextNumberAndTheEarlierOnesKeepTheirs() {
    List<SourceTransaction> first = List.of(invoice("20", ""), invoice("21", ""));
    List<SourceTransaction> later = new ArrayList<>(first);
    later.add(invoice("35", ""));

    assertThat(ids(later)).startsWith(ids(first).toArray(String[]::new)).hasSize(3);
    assertThat(ids(later).getLast()).endsWith("-3");
  }

  @Test
  void aSourceWithOtherIdsInAnotherOrderGivesTheSameIdentifiers() {
    List<SourceTransaction> original =
        List.of(
            invoice("101", ""),
            invoice("102", ""),
            transaction("103", "2026-11-21", null, "-4.50", "", "Karte", ""),
            invoice("104", "TX-1"));
    List<SourceTransaction> rebuilt =
        List.of(
            invoice("7", "TX-1"),
            transaction("3", "2026-11-21", null, "-4.50", "", "Karte", ""),
            invoice("5", ""),
            invoice("1", ""));

    assertThat(ids(rebuilt)).containsExactlyInAnyOrderElementsOf(ids(original));
  }

  @Test
  void countsTheTransactionsWithABankIdAndThoseThatShareOneWithOtherContent() {
    SourceTransaction reused = transaction("3", "2026-11-20", null, "-119", "", "other", "TX-1");

    TransactionIds.Assignment assignment =
        TransactionIds.assign(
            A1,
            List.of(
                invoice("1", "TX-1"),
                invoice("2", "TX-1"),
                reused,
                invoice("4", "TX-2"),
                invoice("5", "TX-2"),
                invoice("6", "")));

    assertThat(assignment.withBankId()).isEqualTo(5);
    assertThat(assignment.sharedBankIds()).isEqualTo(3);
    assertThat(assignment.transactionIds())
        .containsExactly(
            key(reused) + "-1",
            key(reused) + "-2",
            key(reused) + "-3",
            key(invoice("4", "TX-2")) + "-1",
            key(invoice("4", "TX-2")) + "-2",
            key(invoice("6", "")) + "-1");
  }

  @Test
  void manyIdenticalTransactionsAllGetTheirOwnNumber() {
    List<SourceTransaction> many =
        IntStream.rangeClosed(1, 120).mapToObj(i -> invoice(Integer.toString(i), "")).toList();

    assertThat(ids(many)).doesNotHaveDuplicates().last().asString().endsWith("-120");
  }

  private static final AccountNumber WALLET = AccountNumber.parse("WALLET:ABCDEFGHJKLMN:EUR");

  /** A transaction that identifies itself, with an invented id of its source. */
  private static SourceTransaction identified(
      String id, String day, String amount, String sourceId, String part) {
    return new SourceTransaction(
        id,
        LocalDate.parse(day),
        null,
        new BigDecimal(amount),
        false,
        "Invoice " + id,
        "Example Customer",
        "",
        "T0006",
        "",
        "",
        new SourceIdentity(LocalDate.parse(day), sourceId, part));
  }

  /**
   * The vectors of the kind p in docs/architecture.md, each computed a second way from its
   * canonical form, for example {@code printf '%s'
   * 'b1|p|WALLET:ABCDEFGHJKLMN:EUR|2026-11-20|-119|7XY12345AB678901C|m' | sha256sum | cut -c1-32}.
   */
  @Test
  void derivesTheDocumentedVectorsOfTransactionsThatIdentifyThemselves() {
    assertThat(
            TransactionIds.transactionId(
                WALLET, identified("1", "2026-11-20", "-119.00", "7XY12345AB678901C", "m"), 1))
        .isEqualTo("b1-p-ab6f01306a570453af4b360725f81376-1");
    assertThat(
            TransactionIds.transactionId(
                WALLET, identified("2", "2026-11-20", "-3.79", "7XY12345AB678901C", "f"), 1))
        .isEqualTo("b1-p-f0ffa378a28754956ca50f9bfb6e3d25-1");
    assertThat(
            TransactionIds.transactionId(
                AccountNumber.parse("wallet:abcdefghjklmn:usd"),
                identified("3", "2026-11-22", "1234.560", "1ab-23cd 45", "m"),
                1))
        .isEqualTo("b1-p-5f2629f11c8c857a5083f9fdc8adf4c7-1");
    assertThat(
            TransactionIds.transactionId(
                A1, identified("4", "2026-11-21", "0.00", "TX-2026-0001", "m"), 1))
        .isEqualTo("b1-p-5139bf1ca37ab9d58113fd9b8a73177d-1");
    assertThat(
            TransactionIds.canonical(
                "p", WALLET.value(), "2026-11-20", "-119", "7XY12345AB678901C", "m"))
        .isEqualTo("b1|p|WALLET:ABCDEFGHJKLMN:EUR|2026-11-20|-119|7XY12345AB678901C|m");
  }

  /**
   * The vectors with a PayPal key in docs/architecture.md, computed a second way, for example
   * {@code printf '%s' 'b1|p|PAYPAL:AB2CDEFGH3JMN:EUR|2026-11-20|119|1AB34567CD890123E|m' |
   * sha256sum | cut -c1-32}.
   */
  @Test
  void derivesTheDocumentedVectorsOfAPayPalAccount() {
    AccountNumber paypal =
        com.encircle360.oss.bankbote.paypal.PayPalSource.key("AB2CDEFGH3JMN", "EUR");

    assertThat(
            TransactionIds.transactionId(
                paypal, identified("1", "2026-11-20", "119.00", "1AB34567CD890123E", "m"), 1))
        .isEqualTo("b1-p-587057dd27568ab7edebbbb36c64f48f-1");
    assertThat(
            TransactionIds.transactionId(
                paypal, identified("1f", "2026-11-20", "-3.79", "1AB34567CD890123E", "f"), 1))
        .isEqualTo("b1-p-602e97d7a39594ed46f70cfd2788f530-1");
  }

  @Test
  void theIdentifierOfKindPDependsOnTheDayOfTheSourceNotOnTheBookingDateOrTheTexts() {
    SourceTransaction original = identified("1", "2026-11-20", "-119.00", "7XY12345AB678901C", "m");
    SourceTransaction otherBooking =
        new SourceTransaction(
            "9",
            LocalDate.of(2026, 11, 21),
            LocalDate.of(2026, 11, 22),
            new BigDecimal("-119"),
            false,
            "other purpose",
            "other name",
            "DE87123456780000000002",
            "other type",
            "other reference",
            "other bank id",
            original.identity());

    assertThat(TransactionIds.key(WALLET, otherBooking))
        .isEqualTo(TransactionIds.key(WALLET, original));
    assertThat(
            TransactionIds.key(
                WALLET, identified("1", "2026-11-21", "-119", "7XY12345AB678901C", "m")))
        .isNotEqualTo(TransactionIds.key(WALLET, original));
  }

  @Test
  void transactionsThatIdentifyThemselvesAlwaysHaveTheNumberOneAndExactDuplicatesAreMerged() {
    SourceTransaction main = identified("1", "2026-11-20", "-119.00", "7XY12345AB678901C", "m");
    SourceTransaction fee = identified("2", "2026-11-20", "-3.79", "7XY12345AB678901C", "f");
    SourceTransaction listedTwice =
        new SourceTransaction(
            "7",
            main.bookingDate(),
            main.valueDate(),
            main.amount(),
            false,
            main.purpose(),
            main.counterpartyName(),
            main.counterpartyAccount(),
            main.type(),
            main.reference(),
            main.bankId(),
            main.identity());

    TransactionIds.Assignment assignment =
        TransactionIds.assign(WALLET, List.of(main, fee, listedTwice));

    assertThat(assignment.transactions()).containsExactly(main, fee);
    assertThat(assignment.transactionIds())
        .containsExactly(
            "b1-p-ab6f01306a570453af4b360725f81376-1", "b1-p-f0ffa378a28754956ca50f9bfb6e3d25-1");
    assertThat(assignment.merged()).isEqualTo(1);
    assertThat(assignment.unreadable()).isEmpty();
    assertThat(assignment.withBankId()).isZero();
  }

  @Test
  void twoDifferentTransactionsWithTheSameIdentifierAreNeitherDeliveredAndBothUnreadable() {
    SourceTransaction one = identified("1", "2026-11-20", "-119.00", "7XY12345AB678901C", "m");
    SourceTransaction other =
        new SourceTransaction(
            "2",
            one.bookingDate(),
            null,
            one.amount(),
            false,
            "another purpose",
            "",
            "",
            "",
            "",
            "",
            one.identity());
    SourceTransaction fine = identified("3", "2026-11-20", "5", "8XY12345AB678901C", "m");

    TransactionIds.Assignment assignment = TransactionIds.assign(WALLET, List.of(one, other, fine));

    assertThat(assignment.transactions()).containsExactly(fine);
    assertThat(assignment.unreadable())
        .containsExactly(
            new Unreadable(
                "b1-p-ab6f01306a570453af4b360725f81376-1",
                "shares its identifier with a transaction of other content"),
            new Unreadable(
                "b1-p-ab6f01306a570453af4b360725f81376-1",
                "shares its identifier with a transaction of other content"));
    assertThat(assignment.merged()).isZero();
  }

  @Test
  void anIdentityMustBeCompleteAndATransactionWithoutOneIsIdentifiedByItsContent() {
    SourceTransaction plain = invoice("1", "");
    SourceTransaction noId = identified("2", "2026-11-20", "1", " -/ ", "m");
    SourceTransaction noDay =
        new SourceTransaction(
            "3",
            LocalDate.of(2026, 11, 20),
            null,
            BigDecimal.ONE,
            false,
            "",
            "",
            "",
            "",
            "",
            "",
            new SourceIdentity(null, "7XY", "m"));
    SourceTransaction badPart = identified("4", "2026-11-20", "1", "7XY", "M");
    SourceTransaction noPart = identified("5", "2026-11-20", "1", "7XY", null);

    TransactionIds.Assignment assignment =
        TransactionIds.assign(WALLET, List.of(plain, noId, noDay, badPart, noPart));

    assertThat(assignment.transactions()).containsExactly(plain);
    assertThat(assignment.transactionIds())
        .containsExactly(TransactionIds.key(WALLET, plain) + "-1");
    assertThat(TransactionIds.key(WALLET, plain)).startsWith("b1-c-");
    assertThat(assignment.unreadable())
        .containsExactly(
            new Unreadable("2", "has no id of the source"),
            new Unreadable("3", "has no day of the source"),
            new Unreadable("4", "has no part marker of lower case letters"),
            new Unreadable("5", "has no part marker of lower case letters"));
  }

  private static final AccountNumber CARD = AccountNumber.parse("9999123456780001");

  /** A card payment as a source without counterparty and without an id of the bank gives it. */
  private static SourceTransaction cardPayment(String id, String bankId) {
    return new SourceTransaction(
        id,
        LocalDate.of(2026, 11, 21),
        LocalDate.of(2026, 11, 23),
        new BigDecimal("-42.90"),
        false,
        "Beispielmarkt Musterstadt",
        "",
        "",
        "Card payment",
        "",
        bankId);
  }

  /**
   * The vectors of the table in docs/architecture.md for an account known by its number; both must
   * stay identical. Each hash is also derived independently of this code, as {@code printf '%s'
   * 'b1|c|9999123456780001|2026-11-21|2026-11-23|-42.9||BEISPIELMARKTMUSTERSTADT' | sha256sum | cut
   * -c1-32}.
   */
  @Test
  void derivesTheDocumentedVectorsOfAnAccountKnownByItsNumber() {
    assertThat(TransactionIds.transactionId(CARD, cardPayment("1", ""), 1))
        .isEqualTo("b1-c-4f5c5cd8e8076ff4ee5dd929ab15995e-1");
    assertThat(TransactionIds.transactionId(CARD, cardPayment("1", "NONREF"), 2))
        .isEqualTo("b1-c-4f5c5cd8e8076ff4ee5dd929ab15995e-2");
    assertThat(TransactionIds.transactionId(CARD, cardPayment("1", "TX-2026-0001"), 1))
        .isEqualTo("b1-r-1391b3b2bd72c7ecaa8556a4969351c1-1");
  }

  @Test
  void theCanonicalFormOfAnAccountKnownByItsNumberHoldsTheNumberWhereAnIbanAccountHoldsItsIban() {
    assertThat(
            TransactionIds.canonical(
                "c",
                CARD.value(),
                "2026-11-21",
                "2026-11-23",
                TransactionIds.amount(new BigDecimal("-42.90")),
                TransactionIds.text(""),
                TransactionIds.text("Beispielmarkt Musterstadt")))
        .isEqualTo("b1|c|9999123456780001|2026-11-21|2026-11-23|-42.9||BEISPIELMARKTMUSTERSTADT");
    assertThat(
            TransactionIds.canonical(
                "r",
                CARD.value(),
                "2026-11-21",
                TransactionIds.amount(new BigDecimal("-42.90")),
                TransactionIds.text("TX-2026-0001")))
        .isEqualTo("b1|r|9999123456780001|2026-11-21|-42.9|TX20260001");
  }

  @Test
  void equalCardPaymentsOfADayAreNumberedInTheOrderOfTheSourceAndKeepTheirNumbers() {
    SourceTransaction first = cardPayment("7", "");
    SourceTransaction second = cardPayment("12", "");
    SourceTransaction other =
        new SourceTransaction(
            "9",
            LocalDate.of(2026, 11, 21),
            LocalDate.of(2026, 11, 23),
            new BigDecimal("-42.90"),
            false,
            "Beispielmarkt Neustadt",
            "",
            "",
            "Card payment",
            "",
            "");
    String key = TransactionIds.key(CARD, first);

    TransactionIds.Assignment assignment =
        TransactionIds.assign(CARD, List.of(second, other, first));

    assertThat(assignment.transactions()).containsExactly(second, other, first);
    assertThat(assignment.transactionIds())
        .containsExactly(key + "-2", TransactionIds.key(CARD, other) + "-1", key + "-1");
    assertThat(assignment.unreadable()).isEmpty();
    assertThat(assignment.withBankId()).isZero();

    SourceTransaction third = cardPayment("15", "");
    assertThat(TransactionIds.assign(CARD, List.of(third, second, first)).transactionIds())
        .containsExactly(key + "-3", key + "-2", key + "-1");
  }

  @Test
  void theSameTransactionOfTwoAccountsKnownByNumberOrIbanHasDifferentIdentifiers() {
    AccountNumber otherCard = AccountNumber.parse("9999123456780002");

    assertThat(TransactionIds.key(CARD, cardPayment("1", "")))
        .isNotEqualTo(TransactionIds.key(otherCard, cardPayment("1", "")))
        .isNotEqualTo(TransactionIds.key(A1, cardPayment("1", "")));
    assertThat(TransactionIds.key(CARD, cardPayment("1", "TX-1")))
        .isNotEqualTo(TransactionIds.key(otherCard, cardPayment("1", "TX-1")))
        .isNotEqualTo(TransactionIds.key(A1, cardPayment("1", "TX-1")));
  }

  @Test
  void anIbanAccountMixesBothKindsAndTheRunningNumbersCountOnlyTheOthers() {
    SourceTransaction identifiedOne = identified("1", "2026-11-20", "-119.00", "TX-1", "m");

    TransactionIds.Assignment assignment =
        TransactionIds.assign(A1, List.of(invoice("2", ""), identifiedOne, invoice("3", "")));

    assertThat(assignment.transactions())
        .containsExactly(invoice("2", ""), identifiedOne, invoice("3", ""));
    assertThat(assignment.transactionIds())
        .containsExactly(
            key(invoice("2", "")) + "-1",
            TransactionIds.key(A1, identifiedOne) + "-1",
            key(invoice("2", "")) + "-2");
    assertThat(TransactionIds.key(A1, identifiedOne)).startsWith("b1-p-");
  }

  @Test
  void aMissingDigestIsAnError() {
    assertThatThrownBy(() -> TransactionIds.digest("NO-SUCH-DIGEST"))
        .isInstanceOf(IllegalStateException.class)
        .hasMessage("the Java runtime has no NO-SUCH-DIGEST");
  }
}
