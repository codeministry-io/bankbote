package com.encircle360.oss.bankbote.testing;

import com.encircle360.oss.bankbote.account.Iban;
import com.encircle360.oss.bankbote.statements.Statement;
import com.encircle360.oss.bankbote.statements.StatementScan;
import com.encircle360.oss.bankbote.statements.StatementSource;
import com.encircle360.oss.bankbote.statements.UnmappedDirectory;
import java.io.IOException;
import java.nio.charset.StandardCharsets;
import java.nio.file.Path;
import java.util.ArrayList;
import java.util.List;
import java.util.Map;
import java.util.Set;
import java.util.concurrent.ConcurrentHashMap;
import java.util.concurrent.CopyOnWriteArrayList;

/** Statements in memory, with invented content that starts like a PDF. */
public final class FakeStatements implements StatementSource {

  private final Map<Iban, List<Statement>> statements = new ConcurrentHashMap<>();
  private final Map<Path, byte[]> contents = new ConcurrentHashMap<>();
  private final Set<Path> unreadable = ConcurrentHashMap.newKeySet();
  private final Map<Iban, Integer> skipped = new ConcurrentHashMap<>();
  private final Map<Iban, Integer> tooLarge = new ConcurrentHashMap<>();
  private final Map<Iban, Exception> scanFailures = new ConcurrentHashMap<>();
  private final List<UnmappedDirectory> unmapped = new CopyOnWriteArrayList<>();
  private final List<Iban> scanned = new CopyOnWriteArrayList<>();
  private volatile IOException unmappedFailure;

  /** A few bytes that start like a PDF and carry the given marker. */
  public static byte[] pdf(String marker) {
    return ("%PDF-1.4\n% " + marker + "\n%%EOF\n").getBytes(StandardCharsets.UTF_8);
  }

  /**
   * A statement of the account at the given path below the directory of the account, such as {@code
   * 2026/2026-010.pdf}, and the name of its attachment, the account and the path.
   */
  public FakeStatements statement(String iban, String name, byte[] content) {
    Iban account = Iban.parse(iban);
    Path path = Path.of(account.value(), name);
    statements
        .computeIfAbsent(account, key -> new CopyOnWriteArrayList<>())
        .add(new Statement(path, account.value() + "_" + name, name));
    contents.put(path, content);
    return this;
  }

  /** Makes a statement of {@link #statement} fail to read. */
  public FakeStatements unreadable(String iban, String name) {
    unreadable.add(Path.of(Iban.parse(iban).value(), name));
    return this;
  }

  public FakeStatements skipped(String iban, int count) {
    skipped.put(Iban.parse(iban), count);
    return this;
  }

  public FakeStatements tooLarge(String iban, int count) {
    tooLarge.put(Iban.parse(iban), count);
    return this;
  }

  /** Makes the scan of an account throw, an {@link IOException} or a runtime exception. */
  public FakeStatements failScan(String iban, Exception failure) {
    scanFailures.put(Iban.parse(iban), failure);
    return this;
  }

  public FakeStatements unmapped(String maskedIban, int files) {
    unmapped.add(new UnmappedDirectory(maskedIban, files));
    return this;
  }

  public FakeStatements failUnmapped(IOException failure) {
    this.unmappedFailure = failure;
    return this;
  }

  /** The accounts scanned, in order. */
  public List<Iban> scanned() {
    return List.copyOf(scanned);
  }

  @Override
  public StatementScan scan(Iban iban) throws IOException {
    scanned.add(iban);
    Exception failure = scanFailures.get(iban);
    if (failure instanceof IOException io) {
      throw io;
    }
    if (failure instanceof RuntimeException runtime) {
      throw runtime;
    }
    return new StatementScan(
        new ArrayList<>(statements.getOrDefault(iban, List.of())),
        skipped.getOrDefault(iban, 0),
        tooLarge.getOrDefault(iban, 0));
  }

  @Override
  public byte[] read(Statement statement) throws IOException {
    if (unreadable.contains(statement.path())) {
      throw new IOException("unreadable in the test");
    }
    return contents.get(statement.path());
  }

  @Override
  public List<UnmappedDirectory> unmapped(Set<Iban> mapped) throws IOException {
    if (unmappedFailure != null) {
      throw unmappedFailure;
    }
    return List.copyOf(unmapped);
  }
}
