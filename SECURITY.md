# Security and privacy

There is no service here to attack: the code reads a file on your machine and writes to your machine. The risk is privacy.

**If you find something personal in this repository** (an item name, a single purchase, an address, anything that identifies a person), please report it privately: the **Security** tab, then **Report a vulnerability**. Do not open a public issue.

**If you use it with your own data:** backups, the database, the model CSVs and Power BI's cache all hold your item names. They are ignored by git (`.gitignore`), and the tests fail if a data file or a local path is tracked. Close Power BI Desktop without saving: saving writes the model's data beside the report.
