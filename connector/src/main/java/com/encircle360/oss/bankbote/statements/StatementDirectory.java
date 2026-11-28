package com.encircle360.oss.bankbote.statements;

import com.encircle360.oss.bankbote.account.Iban;
import java.io.IOException;
import java.io.InputStream;
import java.nio.channels.Channels;
import java.nio.channels.SeekableByteChannel;
import java.nio.file.FileVisitResult;
import java.nio.file.Files;
import java.nio.file.LinkOption;
import java.nio.file.Path;
import java.nio.file.SimpleFileVisitor;
import java.nio.file.StandardOpenOption;
import java.nio.file.attribute.BasicFileAttributes;
import java.time.Clock;
import java.time.Duration;
import java.util.ArrayList;
import java.util.Collection;
import java.util.Comparator;
import java.util.LinkedHashMap;
import java.util.List;
import java.util.Locale;
import java.util.Map;
import java.util.Optional;
import java.util.Set;
import java.util.stream.Collectors;
import java.util.stream.Stream;
import org.slf4j.Logger;
import org.slf4j.LoggerFactory;

/**
 * The statements Hibiscus stores as files, read from a directory whose first level holds one
 * directory per account, named by its IBAN, as Hibiscus' folder template {@code ${iban}/${jahr}}
 * lays them out. Everything below the directory of an account belongs to that account.
 *
 * <p>The directory is only read. Symbolic links are never followed, neither while looking for files
 * nor when reading one, so nothing outside the directory is read. Hidden entries are ignored, and a
 * file changed within the last minute is left for the next run, because Hibiscus may still be
 * writing it.
 */
public final class StatementDirectory implements StatementSource {

  private static final Logger LOG = LoggerFactory.getLogger(StatementDirectory.class);

  /** How long a file has to stay unchanged before it counts as written. */
  static final Duration SETTLED = Duration.ofMinutes(1);

  private final Path root;
  private final long maxSize;
  private final Set<String> extensions;
  private final Clock clock;

  /**
   * @param directory the directory to read
   * @param maxSize the largest file delivered, in bytes
   * @param extensions the extensions of the files delivered, compared without case
   * @param clock the clock that tells whether a file has settled
   */
  public StatementDirectory(
      Path directory, long maxSize, Collection<String> extensions, Clock clock) {
    this.root = directory.toAbsolutePath().normalize();
    this.maxSize = maxSize;
    this.extensions =
        extensions.stream()
            .map(extension -> extension.toLowerCase(Locale.ROOT))
            .collect(Collectors.toUnmodifiableSet());
    this.clock = clock;
  }

  @Override
  public StatementScan scan(Iban iban) throws IOException {
    Scan scan = new Scan(iban);
    for (Path entry : entries(root)) {
      if (Iban.tryParse(name(entry)).equals(Optional.of(iban))) {
        if (Files.isDirectory(entry, LinkOption.NOFOLLOW_LINKS)) {
          scan.account = entry;
          Files.walkFileTree(entry, scan);
        } else {
          scan.skip("is a symbolic link or no directory");
        }
      }
    }
    scan.statements.sort(Comparator.comparing(Statement::path));
    return new StatementScan(scan.statements, scan.skipped, scan.failed);
  }

  @Override
  public byte[] read(Statement statement) throws IOException {
    Path path = statement.path().toAbsolutePath().normalize();
    if (!path.startsWith(root)) {
      throw new IOException("the statement lies outside the statements directory");
    }
    try (SeekableByteChannel channel =
            Files.newByteChannel(path, StandardOpenOption.READ, LinkOption.NOFOLLOW_LINKS);
        InputStream in = Channels.newInputStream(channel)) {
      byte[] content = in.readNBytes((int) maxSize + 1);
      if (content.length > maxSize) {
        throw new IOException("the statement has grown beyond the size limit");
      }
      return content;
    }
  }

  @Override
  public List<UnmappedDirectory> unmapped(Set<Iban> mapped) throws IOException {
    Map<String, Integer> files = new LinkedHashMap<>();
    for (Path entry : entries(root)) {
      Optional<Iban> iban = Iban.tryParse(name(entry));
      if (iban.isPresent() && mapped.contains(iban.get())) {
        continue;
      }
      boolean directory = Files.isDirectory(entry, LinkOption.NOFOLLOW_LINKS);
      String key = iban.isPresent() && directory ? iban.get().masked() : "none";
      files.merge(key, count(entry), Integer::sum);
    }
    List<UnmappedDirectory> unmapped = new ArrayList<>();
    files.forEach((key, count) -> {
      if (count > 0) {
        unmapped.add(new UnmappedDirectory(key, count));
      }
    });
    return unmapped;
  }

  /** The regular files of an entry, all levels below a directory, hidden ones left out. */
  private static int count(Path entry) throws IOException {
    int[] count = {0};
    Files.walkFileTree(
        entry,
        new SimpleFileVisitor<>() {
          @Override
          public FileVisitResult preVisitDirectory(Path dir, BasicFileAttributes attributes) {
            return hidden(dir) ? FileVisitResult.SKIP_SUBTREE : FileVisitResult.CONTINUE;
          }

          @Override
          public FileVisitResult visitFile(Path file, BasicFileAttributes attributes) {
            if (attributes.isRegularFile() && !hidden(file)) {
              count[0]++;
            }
            return FileVisitResult.CONTINUE;
          }
        });
    return count[0];
  }

  private static List<Path> entries(Path directory) throws IOException {
    try (Stream<Path> list = Files.list(directory)) {
      return list.filter(entry -> !hidden(entry)).sorted().toList();
    }
  }

  private static String name(Path path) {
    return path.getFileName().toString();
  }

  private static boolean hidden(Path path) {
    return name(path).startsWith(".");
  }

  /** The path of a file below the directory of its account, with {@code /} between the levels. */
  private static String sourcePath(Path account, Path file) {
    List<String> names = new ArrayList<>();
    account.relativize(file).forEach(name -> names.add(name.toString()));
    return String.join("/", names);
  }

  private static String extension(Path path) {
    String name = name(path);
    int dot = name.lastIndexOf('.');
    return dot < 0 ? "" : name.substring(dot + 1).toLowerCase(Locale.ROOT);
  }

  /** Walks the directory of one account; a failure to read an entry ends the walk. */
  private final class Scan extends SimpleFileVisitor<Path> {

    private final Iban iban;
    private final List<Statement> statements = new ArrayList<>();
    private Path account;
    private int skipped;
    private int failed;

    Scan(Iban iban) {
      this.iban = iban;
    }

    @Override
    public FileVisitResult preVisitDirectory(Path dir, BasicFileAttributes attributes) {
      return hidden(dir) ? FileVisitResult.SKIP_SUBTREE : FileVisitResult.CONTINUE;
    }

    @Override
    public FileVisitResult visitFile(Path file, BasicFileAttributes attributes) {
      if (hidden(file)) {
        return FileVisitResult.CONTINUE;
      }
      if (!attributes.isRegularFile()) {
        skip("is a symbolic link or no regular file");
      } else if (!extensions.contains(extension(file))) {
        skip(
            "has an extension other than "
                + String.join(", ", extensions.stream().sorted().toList()));
      } else if (attributes
          .lastModifiedTime()
          .toInstant()
          .isAfter(clock.instant().minus(SETTLED))) {
        LOG.info(
            "a statement of account {} changed within the last minute and waits for the next run",
            iban);
      } else if (attributes.size() > maxSize) {
        failed++;
        LOG.warn(
            "a statement of account {} has {} bytes, more than the limit of {}, and is not"
                + " delivered",
            iban,
            attributes.size(),
            maxSize);
      } else {
        statements.add(
            new Statement(file, iban.value() + "_" + name(file), sourcePath(account, file)));
      }
      return FileVisitResult.CONTINUE;
    }

    void skip(String reason) {
      skipped++;
      LOG.warn("an entry in the statements of account {} {} and is skipped", iban, reason);
    }
  }
}
