package com.encircle360.oss.bankbote.erpnext;

/**
 * A document of the DocType Bank Statement of the Bankbote app as Bankbote reads it, never with its
 * file.
 *
 * @param name the name of the document, which Bankbote treats as opaque
 * @param contentSha256 the SHA-256 of the content of its file in lower-case hexadecimal, as the app
 *     computes it
 */
public record StatementDocument(String name, String contentSha256) {}
