import unittest

from verifier import parse_addresses, validate_syntax


class SyntaxTests(unittest.TestCase):
    def test_valid_address(self):
        self.assertTrue(validate_syntax("person+tag@example.com")[0])

    def test_invalid_addresses(self):
        for address in ("", "missing-at.example.com", "a@@example.com", ".a@example.com", "a..b@example.com", "a@-example.com"):
            with self.subTest(address=address):
                self.assertFalse(validate_syntax(address)[0])

    def test_internationalized_domain(self):
        self.assertTrue(validate_syntax("user@bücher.de")[0])

    def test_txt_deduplicates_case_insensitively(self):
        self.assertEqual(parse_addresses("A@example.com\na@example.com\nb@example.com"), ["A@example.com", "b@example.com"])

    def test_csv_email_column(self):
        content = "name,email\nAlice,alice@example.com\nBob,bob@example.com\n"
        self.assertEqual(parse_addresses(content, "contacts.csv"), ["alice@example.com", "bob@example.com"])


if __name__ == "__main__":
    unittest.main()
