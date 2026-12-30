[← Manual](README.md)

# The panel: people, roles and invitations

The panel (`/painel/`) is where the data is filled in. You log in with your
e-mail and your panel password (not the family's view password). The panel's
texts and help are translated into Portuguese and Spanish too.

There are three roles:

| Role | What it can do |
|---|---|
| Owner (superuser, created by `instalar`) | Everything: data, site settings, accounts and roles |
| Administrators (group `Administradores`) | Edit all the family data and the site settings, but not accounts or roles |
| Reviewers (group `Revisores`) | Only look: see the data, change nothing |

The owner creates accounts and gives roles in the panel, under
**Authentication and Authorization**. The rules are in `access/roles.py`.

Under **site settings** (*configurações do site* / *configuración del
sitio*) you choose the family's view password, and you can also set the
family name and the central person (these win over the values in `.env`).
Under **connected devices** (*Aparelhos conectados* / *Dispositivos
conectados*) you can disconnect a device. That only applies to the site
served by Django; see
[Publishing with a password](cloudflare-pages.md).

Safety, in short:

- `servir` refuses to start with debug mode on or with the view password
  turned off.
- Wrong password attempts are limited.
- Passwords are never in the code or in Git; they are stored as hashes.
- Every page asks search engines not to index anything (`robots.txt` and a
  `noindex` tag).

## Filling in the data

- **Person:** only the name is required. The identifier
  (`name-surname-year`, for example `lia-carvalho-1996`) is created by itself
  and never changes. If you delete a person, nobody else receives that
  identifier: the texts that mention them cannot start to speak of another
  person. Dates take `14/03/1962` or just `1962`. A birth or a death
  in the future is refused; an unlikely date (a father younger than his child,
  say) is saved, with a warning.
- **A person who prefers not to show their birthday:** tick "show only the year
  of birth". Visitors no longer see the day, the month or the birth place, and
  the person leaves the birthdays of the news board. Texts and captions do not
  change: check that they do not tell it. If the site is on Cloudflare, publish
  it again; [the older publications](cloudflare-pages.md#changing-the-password-of-the-published-site)
  still have the date until you delete them. Restoring a backup made before you
  ticked it turns it off again: tick it once more.
- **Union:** choose the two people (or just one, when the other parent is
  unknown) and, in the table below, the children and the kind of bond
  (biological, adoptive or foster). Parents, siblings and grandchildren are
  never typed in: the site works them out from the unions.
- **Texts:** written in Markdown, with a few extra links:
  - `[[dalva-oliveira-1944]]` links to a person, showing their full name;
  - `[[dalva-oliveira-1944|grandma Dalva]]` links with the text you choose;
  - `[[lugar:recife]]` shows the name of a place, and
    `[[receita:bolo-de-fuba-da-dalva]]` the title of a recipe (`place:`,
    `recipe:` and `receta:` work too);
  - `[04:12]` links to that minute of the interview.

  Before deleting a person, the panel lists the texts that mention them, with
  a link to correct each one: the export stops while a link points nowhere.
- **Interview:** paste the normal YouTube link (`youtube.com/watch?v=...`
  or `youtu.be/...`).

## Inviting a relative

Only the owner can do this. Each relative gets their own invitation, so the
site knows who is using each phone.

1. In the panel, open the page of the person and press **Invite to the site**
   (*Convidar para o site* / *Invitar al sitio*). This creates their account.
2. Hand it over in one of two ways:
   - **With you:** they point their phone camera at the QR code on the screen.
   - **From far away:** press **Copy message** or **Open WhatsApp** under the
     language they read, and send it to them only.
3. They open the link and press one button. That phone stays connected for a
   year.

An invitation works only once and for 7 days, and the page shows it only
once. If it was lost or expired, press **Invite to the site** again: the
earlier one stops working.

The site then shows your relative a **My page** button (*Minha página* / *Mi
página*) at the top. On the page of anybody else, they read what that person
is to them (*É sua tia-avó* / *Es tu tía abuela*) and the path between the two,
person by person. Whoever enters with the family password does not see this.

The page warns you when the link will not reach your relative:

- **Only this computer:** you opened the panel at `localhost`, so the page
  shows neither the QR code nor the messages. Start the site with
  `python manage.py servir --rede`, open the panel at the address it shows
  and invite again.
- **Only the home Wi-Fi:** there is no public address. The relative must be on
  your Wi-Fi, with this computer on.
- **Connection not protected:** the public address starts with `http://`. Do
  not send the link outside your home.

To invite relatives who are away from home, the site needs an `https://`
address (see [Where to host it](hosting.md)). The static export
(`export_site`) has no accounts or invitations.

**To suspend an account** (or reactivate it): under **accounts** (*contas* /
*cuentas*), tick the account, choose the action in the list above and press
the button beside it (*Executar* / *Ejecutar*). The site then stops
recognising that person on all their devices. They can still enter with the
family password: change it if they should not.

**If a phone is lost,** there is no need to suspend anybody: disconnect that
phone under **connected devices**, and invite the person again on the new one.

**Your own "My page":**

- On your phone: open your own page in the panel and invite yourself, like any
  relative. The link does not work in a browser where the panel is open.
- In the browser where you use the panel: under **accounts**, open your
  account (or add it, with your person) and choose your own login as **panel
  user** (*usuário do painel* / *usuario del panel*).
