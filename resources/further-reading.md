# Further Reading & Resources

Every link on this page was checked when the page was written. Projects move their
documentation; if a link is dead, search the project's site for the page title.

## Official Documentation

- **[Frappe Framework documentation](https://docs.frappe.io/framework)** — the framework guide and API reference
- **[ERPNext documentation](https://docs.frappe.io/erpnext)** — user manual, module by module
- **[Frappe School](https://frappe.school)** — courses from the Frappe team

## Source Code

Reading the source is the fastest way to answer "what does this actually do?".
Check out the branch you run (`version-14`, `version-15`).

- **[frappe/frappe](https://github.com/frappe/frappe)** — the framework. Start with `frappe/model/document.py`, `frappe/handler.py`, `frappe/commands/`
- **[frappe/erpnext](https://github.com/frappe/erpnext)** — ERPNext. Each DocType's JSON and controller are in `erpnext/<module>/doctype/<name>/`
- **[frappe/bench](https://github.com/frappe/bench)** — the `bench` CLI and the production configuration templates
- **[frappe/frappe_docker](https://github.com/frappe/frappe_docker)** — official container images and compose files
- **[frappe/webshop](https://github.com/frappe/webshop)** — e-commerce (split out of ERPNext in v15)
- **[frappe/payments](https://github.com/frappe/payments)** — payment gateway integrations
- **[frappe/helpdesk](https://github.com/frappe/helpdesk)** — a complete app to study
- **[frappe/gantt](https://github.com/frappe/gantt)** — the Gantt chart library used in the desk
- **[awesome-frappe](https://github.com/gavindsouza/awesome-frappe)** — community-maintained list of apps and tools

## Community

- **[Frappe Forum](https://discuss.frappe.io)** — questions and answers; search before asking
- **[Frappe Blog](https://frappe.io/blog)** — release notes and engineering posts
- **[Frappe Cloud](https://frappecloud.com)** — managed hosting by the Frappe team

## Database and Infrastructure

- **[MariaDB Knowledge Base: Optimization and Tuning](https://mariadb.com/kb/en/optimization-and-tuning/)**
- **[MariaDB Knowledge Base: EXPLAIN](https://mariadb.com/kb/en/explain/)**
- **[Redis documentation](https://redis.io/docs/)**
- **[RQ (Redis Queue)](https://python-rq.org)** — the job queue library behind `frappe.enqueue`
- **[Gunicorn documentation](https://docs.gunicorn.org)**
- **[nginx documentation](https://nginx.org/en/docs/)**
- **[Docker documentation](https://docs.docker.com)**
- **[GitHub Actions documentation](https://docs.github.com/en/actions)**

## Testing and Code Quality

- **[Python `unittest`](https://docs.python.org/3/library/unittest.html)** — Frappe's test runner (`bench run-tests`) is built on it
- **[Cypress](https://docs.cypress.io)** — used for Frappe's UI tests (`bench run-ui-tests`)
- **[Ruff](https://docs.astral.sh/ruff/)** — linter and formatter used by Frappe and ERPNext
- **[Flake8](https://flake8.pycqa.org)**

## Security

- **[OWASP Top 10](https://owasp.org/www-project-top-ten/)** — the common web application risks
- **[OAuth 2.0](https://oauth.net/2/)**
- **[Introduction to JSON Web Tokens](https://jwt.io/introduction)**

## Integrations and Monitoring

- **[Stripe documentation](https://docs.stripe.com)** — a good model for payment, webhook and idempotency design
- **[Twilio documentation](https://www.twilio.com/docs)**
- **[Postman Learning Center](https://learning.postman.com)** — exploring and testing REST APIs
- **[Sentry documentation](https://docs.sentry.io)** — error tracking
- **[Grafana documentation](https://grafana.com/docs/)** — dashboards and alerting
- **[Python `logging`](https://docs.python.org/3/library/logging.html)**

## Front End

- **[MDN: Web performance](https://developer.mozilla.org/en-US/docs/Web/Performance)**
- **[Visual Studio Code](https://code.visualstudio.com)** — setup is covered in Chapter 2

## Suggested Order

**New to Frappe:** the framework tutorial in the official documentation, then a
Frappe School course, then Chapters 1–10 of this book with a bench open.

**Building your first production app:** the ERPNext source for the module you are
extending, the forum for the problems others hit, Chapters 14–17 and 22.

**Going deeper:** `frappe/model/`, `frappe/database/` and `frappe/utils/background_jobs.py`
in the framework source, then the bench source for how production is wired together.

## Contributing Back

- Report bugs with steps to reproduce, the version (`bench version`) and the traceback.
- Send small, focused pull requests with tests; follow each repository's contribution guide.
- Answer forum questions. Explaining something is the best check of whether you understand it.
