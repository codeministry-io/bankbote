package com.encircle360.oss.bankbote;

import com.encircle360.oss.bankbote.statements.StatementText;
import org.springframework.boot.SpringApplication;
import org.springframework.boot.autoconfigure.SpringBootApplication;
import org.springframework.boot.context.properties.ConfigurationPropertiesScan;

/** Delivers booked bank transactions from a transaction source to the ERPNext of each company. */
@SpringBootApplication
@ConfigurationPropertiesScan
public class BankboteApplication {

  /**
   * Starts the service; with the single argument {@code --check-statement-text} it only checks that
   * it can read the year and number of the invented statement it carries, and exits with 0 or 1.
   */
  public static void main(String[] args) throws java.io.IOException {
    if (args.length == 1 && args[0].equals("--check-statement-text")) {
      boolean read = StatementText.selfCheck();
      System.out.println("statement text: " + (read ? "read" : "not read"));
      System.exit(read ? 0 : 1);
    }
    SpringApplication.run(BankboteApplication.class, args);
  }
}
