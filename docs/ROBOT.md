# About ZovapexBot

`ZovapexBot/1.0` opens the public website of a business when a Zovapex user asks for a report about it.

- It reads up to 6 pages and checks up to 20 links per report, at least 2 seconds apart, or slower if `robots.txt` asks.
- It obeys `robots.txt`. To keep it away, add:

  ```
  User-agent: ZovapexBot
  Disallow: /
  ```

- It never signs in, fills in forms, solves "are you human" checks or gets around a block.
- Email addresses on a page are removed before anything is stored. Screenshots may still show them.

Questions or objections: open an issue in this repository.
