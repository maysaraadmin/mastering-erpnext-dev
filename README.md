# Mastering ERPNext Development

A book, in Markdown, on building and customizing ERPNext with the Frappe Framework. It targets Frappe/ERPNext **v15**, and its apps are tested on v15 by CI. Notes on how v14 differs are for readers coming from it and are not tested; features that need a newer version are labelled where they appear.

The examples were checked by parsing and against the upstream source, but have not all been run on a live site. Treat them as working drafts and test before relying on them.

Every chapter with exercises has a `SOLUTIONS.md` next to its `README.md`, linked from the exercises.

## Contents

### Part 1: Foundations

| # | Chapter |
|---|---|
| 1 | [The Frappe Mindset - Beyond the ERP](chapter-01-frappe-mindset/README.md) |
| 2 | [The Professional Dev Environment](chapter-02-dev-environment/README.md) |
| 3 | [Anatomy of an App](chapter-03-anatomy-of-app/README.md) |
| 4 | [Advanced DocType Design](chapter-04-advanced-doctypes/README.md) |
| 5 | [The Controller – Document Class Deep Dive](chapter-05-controller-deep-dive/README.md) |
| 6 | [Mastering the Frappe ORM](chapter-06-mastering-orm/README.md) |
| 7 | [Client-Side Mastery with JavaScript](chapter-07-client-side-mastery/README.md) |

### Part 2: Server side, permissions and output

| # | Chapter |
|---|---|
| 8 | [Server Script Hooks & Schedulers - Automation Engine](chapter-08-server-script-hooks/README.md) |
| 9 | [The Permissions System for Developers](chapter-09-permissions-system/README.md) |
| 10 | [Custom Print Formats and Template Design](chapter-10-custom-print-formats/README.md) |
| 45 | [API Development and Integration Mastery](chapter-45-api-development/README.md) |
| 46 | [Advanced Reporting and Data Visualization](chapter-46-advanced-reporting/README.md) |

Chapters 45 and 46 were written after the rest and keep their numbers; read them with this part.

### Part 3: Worked examples

| # | Chapter |
|---|---|
| 11 | [E-commerce Platform Development](chapter-11-ecommerce-platform/README.md) |
| 12 | [CRM System Development](chapter-12-crm-system/README.md) |
| 13 | [Project Management System Development](chapter-13-project-management/README.md) |

### Part 4: Quality and operations

| # | Chapter |
|---|---|
| 14 | [Debugging Like a Pro - Tools & Techniques](chapter-14-debugging/README.md) |
| 15 | [Automated Testing in Frappe - Quality Assurance](chapter-15-automated-testing/README.md) |
| 16 | [Performance Tuning for Developers](chapter-16-performance-tuning/README.md) |
| 17 | [The Production Pipeline - Deployment & Monitoring](chapter-17-production-pipeline/README.md) |

### Part 5: Framework in depth

| # | Chapter |
|---|---|
| 18 | [Hooks Deep Dive — The Extension Architecture](chapter-18-hooks-deep-dive/README.md) |
| 19 | [Workflows — Document Approval Processes](chapter-19-workflows/README.md) |
| 20 | [Translations and Internationalization (i18n)](chapter-20-translations-i18n/README.md) |
| 21 | [Virtual DocTypes and Virtual Fields](chapter-21-virtual-doctypes/README.md) |
| 22 | [Patches and Migrations](chapter-22-patches-and-migrations/README.md) |
| 23 | [JavaScript Asset Bundling](chapter-23-asset-bundling/README.md) |
| 24 | [Monkey Patching — Override Core Without Touching It](chapter-24-monkey-patching/README.md) |
| 25 | [Advanced Bench — Commands, Architecture, and Process Management](chapter-25-advanced-bench/README.md) |
| 26 | [API Patterns — Requests, Responses, and Error Handling](chapter-26-api-patterns/README.md) |
| 27 | [Real-Time Updates, UI Patterns, and Form Interactions](chapter-27-realtime-and-ui/README.md) |
| 28 | [DevOps and Deployment](chapter-28-devops-and-deployment/README.md) |
| 29 | [ERPNext Customization — The Complete Guide](chapter-29-erpnext-customization/README.md) |
| 30 | [Advanced Client-Side Scripting](chapter-30-client-scripting-advanced/README.md) |

### Part 6: Reference and specialised topics

| # | Chapter |
|---|---|
| 31 | [Installation Guide](chapter-31-installation-guide/README.md) |
| 32 | [Snippets & Quick Reference](chapter-32-snippets-and-reference/README.md) |
| 33 | [Interview Preparation Guide](chapter-33-interview-preparation/README.md) |
| 34 | [Advanced UI Patterns](chapter-34-advanced-ui-patterns/README.md) |
| 35 | [External Integrations](chapter-35-external-integrations/README.md) |
| 36 | [Field Type Reference](chapter-36-complete-field-reference/README.md) |
| 37 | [Production vs Development](chapter-37-production-vs-development/README.md) |
| 38 | [Development Tools and Utilities](chapter-38-development-tools-utilities/README.md) |
| 39 | [Multi-Company Setup](chapter-39-multi-company-setup/README.md) |
| 40 | [Data Migration](chapter-40-data-migration/README.md) |
| 41 | [Mobile Development](chapter-41-mobile-development/README.md) |
| 42 | [Advanced Debugging](chapter-42-advanced-debugging/README.md) |
| 43 | [Advanced Testing](chapter-43-comprehensive-testing/README.md) |
| 44 | [Container and Cloud Deployment](chapter-44-cloud-deployment/README.md) |
| 47 | [Enterprise Scenarios](chapter-47-enterprise-scenarios/README.md) |

### Other material

- [Appendix A: Quick Fixes](appendix-a-quick-fixes/README.md)
- [Quick Start Guide](QUICK_START_GUIDE.md), [Common Pitfalls](COMMON_PITFALLS.md), [Security Guide](SECURITY_GUIDE.md), [Migration Guide](MIGRATION_GUIDE.md)
- [resources/](resources/): commands cheatsheet, glossary, further reading and diagrams

## The three project apps

Each folder under `projects/` is an installable Frappe app that depends on ERPNext. See the README in each for setup and behaviour.

| App | Folder | What it does |
|---|---|---|
| `asset_management_app` | [projects/asset_management](projects/asset_management/README.md) | Tracks assets, assignments to employees, maintenance and depreciation |
| `production_planning_app` | [projects/production_planning](projects/production_planning/README.md) | Turns Sales Orders into production schedules and Work Orders |
| `vendor_portal_app` | [projects/vendor_portal](projects/vendor_portal/README.md) | REST API and signed webhook for suppliers |

Tests for the apps are in [chapter-15-automated-testing/tests](chapter-15-automated-testing/tests) and in each app's `tests/` folder. They run on every push through [.github/workflows/ci.yml](.github/workflows/ci.yml).

## Running the apps

### On an existing bench

```bash
# bench can only fetch an app that is its own Git repository, in a folder named after the app
cp -r /path/to/mastering-erpnext-dev/projects/asset_management ~/asset_management_app
cd ~/asset_management_app
git init && git add . && git commit -m "Initial commit"

cd ~/frappe-bench
bench get-app ~/asset_management_app
bench --site your-site.local install-app asset_management_app
```

The site must already have ERPNext installed. Repeat for the other two folders, using the app names from the table above.

### With Docker

The repository includes a copy of [frappe_docker](https://github.com/frappe/frappe_docker). Its `pwd.yml` starts a complete stack and creates a site named `frontend` with ERPNext installed:

```bash
cd frappe_docker
docker compose -f pwd.yml up -d
cd ..
bash environment/install-book-apps.sh     # Windows: .\environment\install-book-apps.ps1
bash environment/run-tests.sh
```

`pwd.yml` pins a v16 ERPNext image. To follow the book on v15, change the `frappe/erpnext` image tag in that file to a v15 tag before starting.

You need Docker, Git and at least 4 GB of RAM.

## Contributing

See [CONTRIBUTING.md](CONTRIBUTING.md).

## License

[GNU General Public License v3](LICENSE). The three project apps declare MIT in their own metadata.
