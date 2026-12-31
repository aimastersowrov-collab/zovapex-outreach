"""The website visitor: a separate service, and the only code that opens other people's websites.

It has no database, no credentials and no customer data. It is given an address and answers with
measurements. Everything it reads is untrusted, so whoever calls it validates the answer.
"""
