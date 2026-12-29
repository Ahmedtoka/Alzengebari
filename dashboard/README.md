# Dashboard

Shows what the assistant did and remembers, and sends it changes. Plain PHP 8.1+ with the sodium and PDO extensions; no packages to install.

- The web root is `dashboard/public`.
- Database settings (`DB_HOST`, `DB_PORT`, `DB_DATABASE`, `DB_USERNAME`, `DB_PASSWORD`) come from the nearest `.env` above this folder. Tables start with `alz_` and are created on first use.
- `public_key.txt` is the public half of the assistant's signing key (`panel.key` next to its data). Only that assistant can write here or make sign-in links.
- To sign in, send `داش بورد` to the assistant from the paired phone. The link works once, for ten minutes.
- Approvals stay in the phone app: nothing on the dashboard can approve a step.

Test: `php tests/panel_test.php`

The Alexandria font is under the SIL Open Font License (`public/font/OFL.txt`).
