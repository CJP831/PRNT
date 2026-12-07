Using PRNT
==========

Accounts and roles
------------------

Choose a role when registering. An email address is required and must be
unique, ignoring case. Roles cannot be changed later; register a separate
account to use another role.

* **Reader:** browse approved articles and newsletters, and manage
  subscriptions.
* **Journalist:** create articles and newsletters, and view and manage your
  own drafts.
* **Editor:** review, approve, edit, and delete articles; manage newsletters,
  publishers, and profiles.

Superusers can also use Django administration at ``/admin/``, but only
superusers with the Editor role can change article approval. Registering as
an editor does not grant Django admin access.

Read and subscribe
------------------

Open **Articles** or **Newsletters** to browse published content. As a reader,
open **Subscriptions**, select publishers and journalists, and save. You will
return to the article list. Only readers can manage subscriptions; journalists
need a separate reader account to subscribe.

Create and publish articles
---------------------------

As a journalist, create an article and choose **Independent** or an associated
publisher. Articles start as drafts. Only users with the Editor role can
approve articles, including independent articles. An editor can open
**Review articles** to review and approve submissions.

Assigning a different publisher to an approved article sends it back for
review. Readers and other journalists see only approved articles.

Newsletters and publishers
--------------------------

Journalists can create and manage their own newsletters and select approved
articles for them. Editors can manage newsletters, publishers, and profiles
through the application. To delete a newsletter, open its detail page, choose
**Delete newsletter**, and confirm. Deleting a newsletter does not delete its
articles. Publishers with articles cannot be deleted.

Notifications
-------------

Publication notifies subscribers. Email uses the console backend by default,
so messages appear in the server terminal. Configure SMTP in ``.env`` to send
real messages.

The approval callback is optional. Set ``APPROVED_ARTICLE_API_TOKEN`` for the
configured callback URL to enable it. If the token is missing, the callback is
skipped but approval and subscriber emails still proceed. Email and callback
failures are logged; check the logs and arrange retries if necessary.
