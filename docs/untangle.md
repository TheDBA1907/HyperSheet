# Untangle Data - v1
Promise: Give us your messy table, we tidy it. Not a penny lost.

INPUT: database tables, CSV, Excel (.xlsx). Three readers, one shared
cleaning engine.
OUTPUT: each table lands clean in its own HyperSheet sheet.
OUT OF SCOPE: images, PDF, email, formula auditing, AI, joins.

FLOW
1. User picks a source and one or more tables or sheets.
2. Show row count first. If large, ask for a filter or row limit.
3. Apply SAFE fixes automatically and list them: extra spaces,
   blank rows, text that is clearly a number.
4. Ask about UNSURE ones, one at a time: same name or not,
   day/month order, is this a subtotal row?
5. Put the clean table in the sheet with a report: rows and totals
   before/after, what changed. One-click undo.

RULES
- Never modify the source. Database: read-only login, SELECT only.
- Never store passwords in files or code.
- Data never leaves the machine.
- Empty is not zero.
- Keep codes as text: account no, IBAN, leading zeros (00123).
- Handle Turkish I/i letters, 1.234,56 and dd.mm.yyyy.
- If a difference in totals cannot be explained, do not load.

BUILD ORDER: 1) CSV  2) Excel  3) SQL Server
