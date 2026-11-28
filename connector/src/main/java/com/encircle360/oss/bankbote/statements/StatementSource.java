package com.encircle360.oss.bankbote.statements;

import com.encircle360.oss.bankbote.account.Iban;
import java.io.IOException;
import java.util.List;
import java.util.Set;

/** Where the electronic account statements come from, read-only. */
public interface StatementSource {

  /** The statements of one account. */
  StatementScan scan(Iban iban) throws IOException;

  /** The content of a statement of {@link #scan}, at most the size limit. */
  byte[] read(Statement statement) throws IOException;

  /** The files that belong to none of the mapped accounts. */
  List<UnmappedDirectory> unmapped(Set<Iban> mapped) throws IOException;
}
