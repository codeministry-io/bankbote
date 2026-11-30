"""The two legs of a transfer between own accounts and the pair of a payment service, without a bench."""

from datetime import date
from unittest import TestCase

from bankbote.reconciliation import transfers
from bankbote.reconciliation.facts import UNKNOWN, Settings
from bankbote.tests import reconciliation_data as data

REFERENCE_FIELD = "bankbote_paypal_bank_reference_id"


def out_to_savings(**values):
	"""500.00 from the giro account to the savings account."""
	defaults = {
		"name": "ACC-BTN-2027-00010",
		"deposit": 0,
		"withdrawal": 500.0,
		"unallocated": 500.0,
		"description": "Transfer",
		"counterparty_name": "Example Company",
		"counterparty_iban": data.SAVINGS_IBAN,
	}
	defaults.update(values)
	return data.row(**defaults)


def in_on_savings(**values):
	defaults = {
		"name": "ACC-BTN-2027-00011",
		"bank_account": data.SAVINGS.name,
		"date": date(2027, 1, 16),
		"deposit": 500.0,
		"withdrawal": 0,
		"unallocated": 500.0,
		"description": "Transfer",
		"counterparty_iban": data.GIRO_IBAN,
	}
	defaults.update(values)
	return data.row(**defaults)


def service_deposit(**values):
	"""The payment service's side of 100.00 sent from the giro account to its balance."""
	defaults = {
		"name": "ACC-BTN-2027-00020",
		"bank_account": data.SERVICE.name,
		"date": date(2027, 1, 13),
		"deposit": 100.0,
		"withdrawal": 0,
		"unallocated": 100.0,
		"description": "Deposit from the bank",
		"counterparty_iban": "",
		"transaction_type": "T0300",
		"fields": ((REFERENCE_FIELD, "1AB23456CD"),),
	}
	defaults.update(values)
	return data.row(**defaults)


def bank_to_service(**values):
	defaults = {
		"name": "ACC-BTN-2027-00021",
		"deposit": 0,
		"withdrawal": 100.0,
		"unallocated": 100.0,
		"description": "PP.1234.PP 1AB23456CD Example Company",
		"counterparty_iban": data.SERVICE_IBAN,
	}
	defaults.update(values)
	return data.row(**defaults)


def found(findings):
	return [(item.kind, item.name, [reason.code for reason in item.reasons]) for item in findings.candidates]


class CounterLegTest(TestCase):
	def find(self, row, rows, settings=None):
		return transfers.find(row, data.ACCOUNTS, rows, settings or Settings())

	def test_the_counter_leg_on_the_account_of_the_counterparty_iban(self):
		findings = self.find(out_to_savings(), [out_to_savings(), in_on_savings()])
		self.assertEqual(
			found(findings),
			[
				(
					"transfer_leg",
					"ACC-BTN-2027-00011",
					["own_account_iban", "amount_equals_document", "within_transfer_window"],
				)
			],
		)
		(candidate,) = findings.candidates
		self.assertEqual(
			[reason.as_dict()["params"] for reason in candidate.reasons],
			[
				{"iban": "DE87…0002", "bank_account": "Savings - Example"},
				{"document": "ACC-BTN-2027-00011"},
				{"days": "2", "window": "5"},
			],
		)
		self.assertEqual((candidate.doctype, candidate.date), ("Bank Transaction", date(2027, 1, 16)))
		self.assertEqual(findings.notes, ())

	def test_finds_the_leg_from_either_side(self):
		findings = self.find(in_on_savings(), [out_to_savings()])
		self.assertEqual([item[1] for item in found(findings)], ["ACC-BTN-2027-00010"])

	def test_needs_the_opposite_direction_the_same_amount_and_the_window(self):
		rows = [
			in_on_savings(name="same direction", deposit=0, withdrawal=500.0),
			in_on_savings(name="other amount", deposit=500.01, unallocated=500.01),
			in_on_savings(name="too late", date=date(2027, 1, 20)),
			in_on_savings(name="too early", date=date(2027, 1, 8)),
			in_on_savings(name="other account", bank_account=data.GIRO.name),
			in_on_savings(name="just in time", date=date(2027, 1, 19)),
		]
		self.assertEqual([item[1] for item in found(self.find(out_to_savings(), rows))], ["just in time"])
		self.assertEqual(found(self.find(out_to_savings(), rows, Settings(transfer_window_days=0))), [])

	def test_nothing_without_an_own_account_with_that_iban(self):
		for iban in (data.OTHER_IBAN, "", UNKNOWN):
			with self.subTest(iban=iban):
				self.assertEqual(
					found(self.find(out_to_savings(counterparty_iban=iban), [in_on_savings()])), []
				)

	def test_an_iban_of_the_rows_own_account_is_no_transfer(self):
		row = out_to_savings(counterparty_iban=data.GIRO_IBAN)
		self.assertEqual(found(self.find(row, [in_on_savings(bank_account=data.GIRO.name)])), [])


class PaymentServicePairTest(TestCase):
	settings = Settings(payment_service_ibans=(data.SERVICE_IBAN,))

	def find(self, row, rows):
		return transfers.find(row, data.ACCOUNTS, rows, self.settings)

	def test_the_service_row_whose_bank_reference_is_in_the_text_of_the_bank_row(self):
		findings = self.find(bank_to_service(), [service_deposit(), service_deposit(name="other", fields=())])
		self.assertEqual(
			found(findings),
			[("service_pair", "ACC-BTN-2027-00020", ["service_reference_in_text", "amount_equals_document"])],
		)
		self.assertEqual(
			findings.candidates[0].reasons[0].as_dict()["params"],
			{
				"reference": "1AB23456CD",
				"service_transaction": "ACC-BTN-2027-00020",
				"bank_transaction": "ACC-BTN-2027-00021",
			},
		)
		self.assertEqual(findings.notes, ())

	def test_the_bank_row_from_the_side_of_the_service(self):
		findings = self.find(service_deposit(), [bank_to_service(withdrawal=99.0, unallocated=99.0)])
		self.assertEqual(
			found(findings), [("service_pair", "ACC-BTN-2027-00021", ["service_reference_in_text"])]
		)
		self.assertEqual(
			findings.candidates[0].reasons[0].as_dict()["params"]["bank_transaction"], "ACC-BTN-2027-00021"
		)

	def test_only_whole_tokens_only_transfer_codes_and_only_the_opposite_direction(self):
		rows = [
			service_deposit(name="part of a token", fields=((REFERENCE_FIELD, "1AB23456C"),)),
			service_deposit(name="a payment", transaction_type="T0006"),
			service_deposit(name="no code", transaction_type=UNKNOWN),
			service_deposit(name="same direction", deposit=0, withdrawal=100.0),
			service_deposit(name="empty reference", fields=((REFERENCE_FIELD, ""),)),
			service_deposit(name="match", transaction_type=" t0403 "),
		]
		self.assertEqual([item[1] for item in found(self.find(bank_to_service(), rows))], ["match"])

	def test_a_bank_row_with_the_services_iban_and_no_service_row_gets_a_note_and_no_suggestion(self):
		findings = self.find(bank_to_service(description="Payment service"), [service_deposit()])
		self.assertEqual(found(findings), [])
		self.assertEqual([note.code for note in findings.notes], ["counterpart_missing"])

	def test_a_service_row_without_a_bank_row_gets_the_note_too(self):
		findings = self.find(service_deposit(), [bank_to_service(description="Something else")])
		self.assertEqual([note.code for note in findings.notes], ["counterpart_missing"])

	def test_no_note_for_other_rows(self):
		for row in (
			bank_to_service(counterparty_iban=data.OTHER_IBAN),
			bank_to_service(counterparty_iban=UNKNOWN),
			service_deposit(transaction_type="T0006"),
			service_deposit(fields=()),
		):
			with self.subTest(row=row.name):
				self.assertEqual(self.find(row, []).notes, ())

	def test_rows_of_unknown_accounts_are_left_out(self):
		row = bank_to_service(bank_account="Closed - Example")
		self.assertEqual(found(self.find(row, [service_deposit()])), [])
		self.assertEqual(found(self.find(service_deposit(), [row])), [])

	def test_a_row_is_never_its_own_counterpart(self):
		row = service_deposit(description="1AB23456CD", deposit=0, withdrawal=100.0)
		self.assertEqual(found(self.find(row, [row])), [])
