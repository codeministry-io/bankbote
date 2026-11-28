package com.encircle360.oss.bankbote.statements;

/**
 * Files in the statements directory that belong to no mapped account and go nowhere.
 *
 * @param iban the masked IBAN the directory is named by, or {@code none} for files that are not
 *     below a directory named by a valid IBAN
 * @param files the regular files found there
 */
public record UnmappedDirectory(String iban, int files) {}
