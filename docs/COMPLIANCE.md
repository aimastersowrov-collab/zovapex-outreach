# Compliance

This is an engineering interpretation, **not legal advice**. Rules marked "confirm" were taken from secondary sources. Counsel should review the default policies before the first live send.

## How it works

Eligibility is computed by code from recorded facts, versioned, and stored with its reasons. It is computed at draft time and again immediately before sending. Three results exist: `eligible`, `ineligible`, `uncertain`. **Only `eligible` can be sent.** No AI score, role or automation mode overrides it.

Facts used: recipient country, recipient type, address source URL and context, any "no unsolicited email" notice, relevance to the recipient's role, consent records, suppression, verification status.

## Default country policies

| Country | Default | Basis |
|---|---|---|
| United States | Eligible unless suppressed | CAN-SPAM is opt-out. Requires accurate headers, postal address, working opt-out. Harvested addresses aggravate violations (confirm) |
| United Kingdom | Eligible for corporate subscribers; sole traders and ordinary partnerships need consent; unknown type is uncertain | [ICO B2B guidance](https://ico.org.uk/for-organisations/direct-marketing-and-privacy-and-electronic-communications/business-to-business-marketing/) |
| Australia | Consent required. Inferred consent only with conspicuous publication, role relevance, no refusal notice, and a person confirming | [ACMA](https://www.acma.gov.au/avoid-sending-spam), Spam Act 2003 Sch. 2 cl. 4 |
| Canada | Consent required. Implied consent only when the recipient published the address themselves, no refusal notice, role relevance, all documented | [CRTC guidance](https://crtc.gc.ca/eng/com500/guide.htm) |
| Germany, Austria, Poland, Spain | Prior express consent | Secondary sources; confirm |
| Other EU | Uncertain until a country policy is enabled by an admin after legal review | Rules differ by member state |
| Anywhere else | Uncertain | No policy defined |

## Address collection in Australia

The Spam Act restricts supplying, acquiring and using **address-harvesting software**, described by ACMA as software designed or marketed to search the internet for addresses and collect them. An automatic email finder pointed at Australian sites is plausibly within that. The same concern exists under Canadian law.

Default until counsel advises otherwise: for AU and CA leads, automatic address extraction is off. The product shows the contact page and a person records the address and its context.

Implemented so far: website research removes email addresses from page text before anything leaves the visitor, in every country; screenshots may still show them. The Foursquare loader never reads the dataset's `email` column, and CSV import does not import email columns and says so. Addresses arrive with provenance and consent records in Sprint 05.

## In every message

Sender name and company, valid postal address, reason for contact, visible unsubscribe link, and RFC 8058 one-click `List-Unsubscribe` headers. Drafts without these cannot be approved.

## Suppression

Unsubscribe, complaint, hard bounce or a "do not contact" reply suppresses the address at once, stops all campaigns and follow-ups, and survives contact deletion as a hash. Users can add entries; removal requires Admin, a reason and an audit entry, and is not possible for unsubscribes and complaints.

## Verification status mapping

| ZeroBounce | Ours |
|---|---|
| `valid` | Valid (Role-based if `sub_status` is a role value) |
| `invalid` | Invalid |
| `catch-all` | Catch-all |
| `unknown` | Unknown |
| `do_not_mail` + `disposable` | Disposable |
| `do_not_mail` + role value | Role-based |
| `spamtrap`, `abuse`, other `do_not_mail` | Risky |

Syntax and MX checks alone never produce `Valid`. Only `Valid` sends by default; `Role-based` is a tenant opt-in.

## Data subject rights

Export and erasure by email address, scoped to an organization. Under GDPR the customer is the controller and Zovapex the processor, so a DPA, a sub-processor list and Article 14 notice wording are needed before EU or UK launch.
