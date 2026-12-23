# Security

Please tell us about a security problem in this package or in the ZuvoSign API privately, by email to
hello@zuvosign.com, with "Security" in the subject. Do not open a public issue for it.

Tell us what you found, how to reproduce it, and which version you used. We answer within a few working days and tell
you when it is fixed. Please give us a fair time to fix it before you speak about it in public.

What this package does to keep your key safe:

- The key is sent only over https (plain http is allowed only for localhost, 127.0.0.1 and [::1]).
- The key is never printed, never part of `repr()`, and the command line tool reads it only from the environment.
- Redirects are not followed, so the key never goes to another host.
- Webhook signatures are compared in constant time, and old signatures are refused.
