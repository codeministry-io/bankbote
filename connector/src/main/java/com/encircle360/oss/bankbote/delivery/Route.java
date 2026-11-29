package com.encircle360.oss.bankbote.delivery;

import com.encircle360.oss.bankbote.account.AccountKey;

/**
 * The one target an account of a source is delivered to.
 *
 * @param account the IBAN or account number of the account
 * @param target the name of the target
 */
public record Route(AccountKey account, String target) {}
