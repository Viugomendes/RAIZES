[← Manual](README.md)

# E-mail with Gmail

E-mail sends the panel password (in `instalar`) and the "forgot my password"
link. Without e-mail set up nothing leaves the computer:

- `instalar` shows the panel password once on the screen: write it down right
  away;
- the "forgot my password" link is written to a file in `data/emails/` (or
  `demo/emails/`). After using the link, delete the file.

A Gmail account with an "app password" is free and enough for a family:

1. Sign in to the Google account that will send (it can be one created just
   for this).
2. At <https://myaccount.google.com/security>, turn on **2-Step
   Verification**.
3. Open <https://myaccount.google.com/apppasswords>, type the name `Raízes`
   and click **Create**. Sixteen letters appear: that is the app password.
4. Write in `.env` (with your whole Gmail address in both places, and the app
   password without the spaces):

   ```
   RAIZES_EMAIL_HOST=smtp.gmail.com
   RAIZES_EMAIL_PORT=587
   RAIZES_EMAIL_USER=yourfamily@example.com
   RAIZES_EMAIL_PASSWORD=abcdefghijklmnop
   RAIZES_EMAIL_FROM=yourfamily@example.com
   ```

5. Restart `servir`.

Any other e-mail service works the same way, with its own details. The
connection is always encrypted: port 465 uses TLS from the start; the others
(such as 587) use STARTTLS.
