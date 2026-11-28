package com.encircle360.oss.bankbote.statements;

import static org.assertj.core.api.Assertions.assertThat;
import static org.assertj.core.api.Assertions.assertThatThrownBy;
import static org.junit.jupiter.api.Assumptions.assumeTrue;

import com.encircle360.oss.bankbote.account.Iban;
import java.io.IOException;
import java.nio.charset.StandardCharsets;
import java.nio.file.AccessDeniedException;
import java.nio.file.Files;
import java.nio.file.Path;
import java.nio.file.attribute.FileTime;
import java.nio.file.attribute.PosixFilePermissions;
import java.time.Clock;
import java.time.Instant;
import java.time.ZoneId;
import java.util.List;
import java.util.Set;
import org.junit.jupiter.api.BeforeEach;
import org.junit.jupiter.api.Test;
import org.junit.jupiter.api.extension.ExtendWith;
import org.junit.jupiter.api.io.TempDir;
import org.springframework.boot.test.system.CapturedOutput;
import org.springframework.boot.test.system.OutputCaptureExtension;

/** The statements directory as Hibiscus lays it out: one directory per account, by IBAN. */
@ExtendWith(OutputCaptureExtension.class)
class StatementDirectoryTest {

  static final String A1 = "DE17123456780000000001";
  static final String A2 = "DE87123456780000000002";
  static final String UNMAPPED = "DE06123456780000000005";
  static final long LIMIT = 1000;
  private static final Instant NOW = Instant.parse("2026-11-27T09:00:00Z");
  private static final Clock CLOCK = Clock.fixed(NOW, ZoneId.of("Europe/Berlin"));

  @TempDir Path dir;
  private Path root;
  private Path outside;
  private StatementDirectory directory;

  @BeforeEach
  void create() throws IOException {
    root = Files.createDirectory(dir.resolve("kontoauszuege"));
    outside = Files.createDirectory(dir.resolve("outside"));
    directory = new StatementDirectory(root, LIMIT, List.of("pdf"), CLOCK);
  }

  private Path file(String path, String content) throws IOException {
    return file(root, path, content);
  }

  private static Path file(Path base, String path, String content) throws IOException {
    Path file = base.resolve(path);
    Files.createDirectories(file.getParent());
    Files.writeString(file, content);
    Files.setLastModifiedTime(file, FileTime.from(NOW.minusSeconds(120)));
    return file;
  }

  private static List<String> names(StatementScan scan) {
    return scan.statements().stream().map(Statement::fileName).toList();
  }

  @Test
  void readsEverythingBelowTheDirectoryOfTheAccountAndNothingOfOtherAccounts() throws Exception {
    file(A1 + "/2026/2026-010.pdf", "%PDF-1.4 A1 10");
    file(A1 + "/2025/2025-012.pdf", "%PDF-1.4 A1 12");
    file(A1 + "/2026-001.pdf", "%PDF-1.4 A1 1");
    file(A2 + "/2026/2026-010.pdf", "%PDF-1.4 A2 10");

    StatementScan scan = directory.scan(Iban.parse(A1));

    assertThat(names(scan))
        .containsExactly(A1 + "_2025-012.pdf", A1 + "_2026-001.pdf", A1 + "_2026-010.pdf");
    assertThat(scan.skipped()).isZero();
    assertThat(scan.failed()).isZero();
    assertThat(directory.read(scan.statements().getLast()))
        .isEqualTo("%PDF-1.4 A1 10".getBytes(StandardCharsets.UTF_8));
  }

  @Test
  void findsTheDirectoryOfAnAccountWithSpacesOrLowerCaseInItsName() throws Exception {
    file("de17 1234 5678 0000 0000 01/2026/2026-001.pdf", "%PDF-1.4");

    assertThat(names(directory.scan(Iban.parse(A1)))).containsExactly(A1 + "_2026-001.pdf");
  }

  @Test
  void anAccountWithoutDirectoryHasNoStatements() throws Exception {
    assertThat(directory.scan(Iban.parse(A1))).isEqualTo(new StatementScan(List.of(), 0, 0));
  }

  @Test
  void ignoresHiddenFilesAndHiddenDirectories() throws Exception {
    file(A1 + "/2026/.2026-001.pdf.part", "%PDF");
    file(A1 + "/.trash/2026-002.pdf", "%PDF");
    file("." + A1 + "/2026-003.pdf", "%PDF");

    assertThat(directory.scan(Iban.parse(A1))).isEqualTo(new StatementScan(List.of(), 0, 0));
  }

  @Test
  void skipsOtherExtensionsAndComparesWithoutCase(CapturedOutput output) throws Exception {
    file(A1 + "/2026/2026-001.PDF", "%PDF");
    file(A1 + "/2026/2026-001.xml", "<x/>");
    file(A1 + "/2026/README", "x");

    StatementScan scan = directory.scan(Iban.parse(A1));

    assertThat(names(scan)).containsExactly(A1 + "_2026-001.PDF");
    assertThat(scan.skipped()).isEqualTo(2);
    assertThat(output.getAll())
        .contains(
            "an entry in the statements of account DE17…0001 has an extension other than pdf and"
                + " is skipped")
        .doesNotContain(A1, "README", "2026-001");
  }

  @Test
  void neverFollowsASymbolicLinkOutOfTheDirectory(CapturedOutput output) throws Exception {
    Path secret = file(outside, "secret.pdf", "%PDF outside");
    Path elsewhere = file(outside, "elsewhere/2026-001.pdf", "%PDF outside").getParent();
    Files.createDirectories(root.resolve(A1 + "/2026"));
    Files.createSymbolicLink(root.resolve(A1 + "/2026/2026-001.pdf"), secret);
    Files.createSymbolicLink(root.resolve(A1 + "/2025"), elsewhere);
    Files.createSymbolicLink(root.resolve(A2), elsewhere);

    StatementScan inA1 = directory.scan(Iban.parse(A1));
    StatementScan inA2 = directory.scan(Iban.parse(A2));

    assertThat(inA1).isEqualTo(new StatementScan(List.of(), 2, 0));
    assertThat(inA2).isEqualTo(new StatementScan(List.of(), 1, 0));
    assertThat(output.getAll())
        .contains(
            "an entry in the statements of account DE17…0001 is a symbolic link or no regular file"
                + " and is skipped")
        .contains(
            "an entry in the statements of account DE87…0002 is a symbolic link or no directory"
                + " and is skipped");
  }

  @Test
  void readsNeitherALinkSwappedInAfterTheScanNorAPathOutsideNorMoreThanTheLimit() throws Exception {
    Path statement = file(A1 + "/2026/2026-001.pdf", "%PDF-1.4");
    StatementScan scan = directory.scan(Iban.parse(A1));
    Files.delete(statement);
    Files.createSymbolicLink(statement, file(outside, "secret.pdf", "%PDF outside"));

    assertThatThrownBy(() -> directory.read(scan.statements().getFirst()))
        .isInstanceOf(IOException.class);
    assertThatThrownBy(
            () -> directory.read(new Statement(root.resolve("../outside/secret.pdf"), "x.pdf")))
        .isInstanceOf(IOException.class)
        .hasMessage("the statement lies outside the statements directory");
    Files.delete(statement);
    Files.writeString(statement, "x".repeat((int) LIMIT + 1));
    assertThatThrownBy(() -> directory.read(scan.statements().getFirst()))
        .isInstanceOf(IOException.class)
        .hasMessage("the statement has grown beyond the size limit");
  }

  @Test
  void leavesAFileChangedWithinTheLastMinuteForTheNextRun(CapturedOutput output) throws Exception {
    Path writing = file(A1 + "/2026/2026-002.pdf", "%PDF");
    Files.setLastModifiedTime(writing, FileTime.from(NOW.minusSeconds(59)));
    Path settled = file(A1 + "/2026/2026-001.pdf", "%PDF");
    Files.setLastModifiedTime(settled, FileTime.from(NOW.minusSeconds(60)));

    assertThat(names(directory.scan(Iban.parse(A1)))).containsExactly(A1 + "_2026-001.pdf");
    assertThat(output.getAll())
        .contains(
            "a statement of account DE17…0001 changed within the last minute and waits for the"
                + " next run");
  }

  @Test
  void countsAFileLargerThanTheLimitAsFailedAndDeliversOneAtTheLimit(CapturedOutput output)
      throws Exception {
    file(A1 + "/2026/2026-001.pdf", "x".repeat((int) LIMIT));
    file(A1 + "/2026/2026-002.pdf", "x".repeat((int) LIMIT + 1));

    StatementScan scan = directory.scan(Iban.parse(A1));

    assertThat(names(scan)).containsExactly(A1 + "_2026-001.pdf");
    assertThat(scan.failed()).isEqualTo(1);
    assertThat(directory.read(scan.statements().getFirst())).hasSize((int) LIMIT);
    assertThat(output.getAll())
        .contains(
            "a statement of account DE17…0001 has 1001 bytes, more than the limit of 1000, and is"
                + " not delivered");
  }

  @Test
  void aDirectoryThatCannotBeReadFailsTheScan() throws Exception {
    Path locked = Files.createDirectories(root.resolve(A1 + "/2026"));
    Files.setPosixFilePermissions(locked, PosixFilePermissions.fromString("---------"));
    try {
      assumeTrue(!Files.isReadable(locked), "the tests run as a user who can read anything");
      assertThatThrownBy(() -> directory.scan(Iban.parse(A1)))
          .isInstanceOf(AccessDeniedException.class);
    } finally {
      Files.setPosixFilePermissions(locked, PosixFilePermissions.fromString("rwx------"));
    }
  }

  @Test
  void countsTheFilesOfUnmappedAccountsAndOfDirectoriesNamedByNoIban() throws Exception {
    file(A1 + "/2026/2026-001.pdf", "%PDF");
    file(UNMAPPED + "/2026/2026-001.pdf", "%PDF");
    file(UNMAPPED + "/2026/2026-002.xml", "<x/>");
    file(UNMAPPED + "/2026/.hidden.pdf", "%PDF");
    file(UNMAPPED + "/.trash/2026-003.pdf", "%PDF");
    file("not-an-iban/2026/2026-001.pdf", "%PDF");
    file("loose.pdf", "%PDF");
    file(".hidden/2026-001.pdf", "%PDF");
    Files.createDirectory(root.resolve(A2));
    Files.createSymbolicLink(root.resolve("DE60123456780000000003"), outside);
    file(outside, "2026-001.pdf", "%PDF");

    List<UnmappedDirectory> unmapped = directory.unmapped(Set.of(Iban.parse(A1)));

    assertThat(unmapped)
        .containsExactly(new UnmappedDirectory("DE06…0005", 2), new UnmappedDirectory("none", 2));
  }

  @Test
  void aMissingDirectoryFailsTheScan() throws Exception {
    StatementDirectory missing =
        new StatementDirectory(dir.resolve("missing"), LIMIT, List.of("pdf"), CLOCK);

    assertThatThrownBy(() -> missing.scan(Iban.parse(A1))).isInstanceOf(IOException.class);
    assertThatThrownBy(() -> missing.unmapped(Set.of())).isInstanceOf(IOException.class);
  }

  @Test
  void aStatementShowsNoPathOrNameInItsText() {
    assertThat(new Statement(root.resolve(A1 + "/2026-001.pdf"), A1 + "_2026-001.pdf"))
        .hasToString("Statement");
  }

  @Test
  void givesEachStatementItsPathBelowTheDirectoryOfItsAccountAndItsNameThere() throws Exception {
    file(A1 + "/2026/2026-010.pdf", "%PDF-1.4 A1 10");
    file(A1 + "/2026-001.pdf", "%PDF-1.4 A1 1");
    file(A1 + "/archiv/2025/12/2025-012.pdf", "%PDF-1.4 A1 12");

    StatementScan scan = directory.scan(Iban.parse(A1));

    assertThat(scan.statements())
        .extracting(Statement::sourcePath, Statement::sourceName)
        .containsExactly(
            org.assertj.core.groups.Tuple.tuple("2026-001.pdf", "2026-001.pdf"),
            org.assertj.core.groups.Tuple.tuple("2026/2026-010.pdf", "2026-010.pdf"),
            org.assertj.core.groups.Tuple.tuple("archiv/2025/12/2025-012.pdf", "2025-012.pdf"));
    assertThat(new Statement(root.resolve(A1 + "/2026-002.pdf"), A1 + "_2026-002.pdf").sourcePath())
        .isEqualTo("2026-002.pdf");
  }
}
