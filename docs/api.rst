API guide
=========

Authentication
--------------

The API uses token authentication. With the server running, use this
PowerShell example to obtain a token and list approved articles:

.. code-block:: powershell

   $credentials = Get-Credential -Message 'Enter your PRNT login'
   $body = @{
       username = $credentials.UserName
       password = $credentials.GetNetworkCredential().Password
   } | ConvertTo-Json
   $response = Invoke-RestMethod -Method Post `
       -Uri 'http://127.0.0.1:8000/api/token/' `
       -ContentType 'application/json' -Body $body
   $headers = @{ Authorization = "Token $($response.token)" }
   Invoke-RestMethod -Uri 'http://127.0.0.1:8000/api/articles/' -Headers $headers

Use the username, not the email address, to obtain a token. Send the token in
the ``Authorization`` header on protected requests and never commit or share
it. Missing, invalid, and inactive-account tokens receive ``401``; a user
without the required role receives ``403``.

Endpoints
---------

* ``GET /api/articles/``: authenticated users can list approved articles.
* ``GET /api/articles/<id>/``: editors can view all articles, journalists can
  also view their own drafts, and other users can view approved articles.
* ``GET /api/articles/subscribed/``: readers can view approved articles from
  their subscriptions.
* ``POST /api/articles/``: journalists can submit an independent article using
  ``title`` and ``content``.
* ``PUT`` or ``DELETE /api/articles/<id>/``: editors, or journalists for their
  own articles.
* ``POST /api/articles/<id>/approve/``: only users with the Editor role can
  approve an article, including an independent article.
* ``POST /api/approved/``: authenticated approval callback. Its JSON payload
  contains ``id``, ``title``, ``content``, ``source``, and ``source_name``;
  valid input receives ``202``.

The project README includes additional request examples and callback setup.
