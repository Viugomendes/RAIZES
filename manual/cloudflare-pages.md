[← Manual](README.md)

# Publishing with a password (Cloudflare Pages)

The free option without a server: the exported site (ready-made pages) lives
on Cloudflare, and the panel stays on your computer only. Before showing
anything, Cloudflare asks for the family password. Whoever gets it right stays
logged in for a year on that device; after 10 wrong passwords, that connection
waits 15 minutes.

You need a free [Cloudflare account](https://dash.cloudflare.com/sign-up) and
[Node.js](https://nodejs.org/) installed. Type the commands in a terminal, in
the project folder.

**The first time:**

1. Connect to your account (the browser opens and asks you to allow it) and
   create the project:

   ```
   npx wrangler login
   npx wrangler pages project create raizes
   ```

2. Choose the password of the published site. The command asks for it, and it
   is kept only on Cloudflare. Use a long one: four or more random words, not a
   name, a date or a saying of the family.

   ```
   npx wrangler pages secret put SITE_PASSWORD
   ```

3. Close the site for when the free quota runs out. Each page, photo or file
   that somebody opens counts, up to 100,000 a day. After that, unless you do
   this, Cloudflare shows the site **without asking for the password**. In the
   [Cloudflare dashboard](https://dash.cloudflare.com/), open **Workers &
   Pages**, choose the project (`raizes`), go to **Settings > Runtime > Fail
   open / closed** and choose **Fail closed**. If the quota runs out, visitors
   then see an error page until midnight UTC, and never the family
   ([Cloudflare's explanation](https://developers.cloudflare.com/pages/functions/routing/#fail-open--closed)).

## Publishing

Every time you want to publish (the first time too), on Windows (PowerShell):

```
python manage.py export_site; if ($?) { npx wrangler pages deploy }
```

On macOS or Linux:

```
python manage.py export_site && npx wrangler pages deploy
```

Written like this, in one line, nothing is published when the export fails. On
two lines, a failed export would be followed by publishing the **previous** site,
perhaps with something you had just removed.

The last command shows the address of the site. Open it: you must see a page
that asks for the password, and the family only after typing it.

**Do not publish the real family before checking that the password works and
that the project is in "Fail closed".** You can check with the invented family
first.

**This password is not the one of the panel.** Changing the family password in
the panel, or disconnecting a device there, only applies to the site served by
`servir`. The panel's device list does not show who came in through Cloudflare
either. To change the password of the published site, see
[below](#changing-the-password-of-the-published-site).

## Optional settings

- **A stricter count of wrong passwords** (recommended): run
  `npx wrangler kv namespace create RAIZES_KV` and copy the `id` it shows into
  [wrangler.toml](../wrangler.toml), as its comments explain. See
  [what the limit guarantees](#what-the-limit-of-wrong-passwords-guarantees).
- **The name and the language of the password page:** `SITE_TITLE` and
  `SITE_LANGUAGE` (`pt-br` or `es`), also in [wrangler.toml](../wrangler.toml). The
  page speaks Portuguese or Spanish, like the browser; `SITE_LANGUAGE` is for
  browsers in any other language, which otherwise get Portuguese.
- **Trying the password on your computer,** without publishing: after
  `export_site`, run the command below and open <http://127.0.0.1:8788/>.

  ```
  npx wrangler pages dev dist --binding SITE_PASSWORD=a-test-password
  ```

The password page is in [functions/_middleware.js](../functions/_middleware.js).

## Changing the password of the published site

1. Choose the new password and publish again. The new one only works after
   publishing:

   ```
   npx wrangler pages secret put SITE_PASSWORD
   ```

   Then export and publish with the line for your system, [above](#publishing).

   Everyone has to type the new password.

2. If the old password got out, also delete the older publications. Cloudflare
   calls each one a "deployment" and keeps the 100 most recent, each at an
   address of its own (`https://<letters-and-numbers>.raizes.pages.dev`), with
   the **old password** and the old pages.

   ```
   npx wrangler pages deployment list --project-name raizes
   npx wrangler pages deployment delete <DEPLOYMENT_ID> --project-name raizes
   ```

   The first command shows the ID of each one. Repeat the second for all except
   the newest, which is the site itself. The list may show only some of them:
   list and delete again until only the newest is left. If it refuses because
   the deployment has an alias, add `--force`. It cannot be undone, but nothing
   is lost: the site can always be exported again.

Do not use "Rollback to this deployment" in the dashboard for a deployment from
before the change: the old password would come back with it.

Cloudflare's pages:
[secrets](https://developers.cloudflare.com/pages/functions/bindings/#secrets),
[deployments and how to delete them](https://developers.cloudflare.com/pages/configuration/preview-deployments/).

## What the limit of wrong passwords guarantees

You do not need this to publish: it is for whoever wants the details. The limit
slows guessing down a lot, but it is not exact:

- Cloudflare runs many copies of the function. Each one lets a connection try
  10 times every 15 minutes, even when the attempts arrive all at once.
- With `RAIZES_KV` the copies share the count, but they can take a minute or
  more to see it. Somebody whose attempts reach many copies at the same time
  gets more than 10. Without it, each copy counts alone and forgets when it
  stops.
- If `RAIZES_KV` fails or its free daily quota runs out, each copy goes on
  counting alone and the right password still works.
- Somebody with many addresses gets 10 attempts with each one. An IPv6
  connection counts by its /64, but one person may have many /64s.

That is why the password must be long: with four random words from a list of
several thousand, even all the 100,000 requests of every day would need
millions of years.

**Optional, only with your own domain managed by Cloudflare:** its free plan has
one rate limiting rule that also stops bursts before they reach the password
page. It does not cover the `pages.dev` addresses, so first
[redirect them to your domain](https://developers.cloudflare.com/pages/how-to/redirect-to-custom-domain/)
(with "Include subdomains" on). Then, in the dashboard, inside the domain:

1. Open **Security rules** and choose **Create rule > Rate limiting rules**.
2. Give it a name. Field **URI Path**, operator **equals**, value `/__login`.
3. **When rate exceeds**: 5 requests in 10 seconds, the same **IP**.
4. **Then take action**: **Block**, for 10 seconds. Choose **Deploy**.

The free plan only offers those 10 seconds, and each Cloudflare data centre
counts separately
([details](https://developers.cloudflare.com/waf/rate-limiting-rules/)): it
helps, but it does not replace a long password.
