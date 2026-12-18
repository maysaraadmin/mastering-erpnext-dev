# Frappe / Bench Commands Cheatsheet

Every command below was checked against the source of **bench** and **Frappe
version-15**. Commands differ between versions, so when in doubt ask the tool itself:

```bash
bench --help                      # bench commands
bench --site mysite --help        # framework commands
bench <command> --help            # options of one command
```

Two kinds of commands share the `bench` executable:

- **Bench commands** manage the bench directory (apps, processes, configuration files). Run them from the bench folder; they take no site.
- **Framework commands** act on a site. Pass `--site <name>` (or `--site all`), or set a default with `bench use <name>`.

`mysite` and `myapp` are placeholders.

## Bench and Apps

```bash
bench init frappe-bench --frappe-branch version-15   # create a bench
bench new-app myapp                                   # scaffold a new app
bench get-app erpnext --branch version-15             # fetch an app by name
bench get-app https://github.com/org/myapp --branch main   # ... or by git URL
bench remove-app myapp                                # remove an app from the bench
bench exclude-app myapp                               # skip this app in `bench update`
bench include-app myapp                               # undo exclude-app
bench switch-to-branch version-15 frappe erpnext      # switch apps to a branch
bench pip install <package>                           # pip inside the bench virtualenv
bench version                                         # versions of installed apps
bench src                                             # print the bench repository path
```

## Sites

```bash
bench new-site mysite                                 # prompts for DB root and Administrator passwords
bench new-site mysite --db-type postgres              # PostgreSQL instead of MariaDB
bench new-site mysite --install-app erpnext           # install an app while creating
bench use mysite                                      # set the default site
bench --site mysite install-app myapp
bench --site mysite uninstall-app myapp               # add --dry-run to preview
bench --site mysite list-apps
bench --site mysite reinstall                         # wipe and reinstall: deletes all data
bench drop-site mysite                                # delete the site (archives it by default)
bench --site mysite add-to-hosts                      # add the site to /etc/hosts (development)
bench --site mysite browse --user Administrator       # open the site, logged in (developer mode)
```

## Running in Development

```bash
bench start                                           # all development processes (Procfile)
bench --site mysite serve --port 8001                 # web server only
bench watch                                           # rebuild assets on change
bench build                                           # build assets for all apps
bench build --app myapp                               # build one app
bench --site mysite console                           # IPython shell with frappe connected
bench --site mysite console --autoreload              # ... reloading changed modules
bench --site mysite mariadb                           # database shell for the site
bench --site mysite execute myapp.utils.my_function   # call a function by dotted path
bench --site mysite execute myapp.utils.my_function --kwargs "{'days': 7}"
```

`execute` takes a Python dotted path, not SQL. For SQL use `bench --site mysite mariadb`.

## Migrations, Patches and Schema

```bash
bench --site mysite migrate                           # sync schema, run patches, sync fixtures
bench --site all migrate                              # every site in the bench
bench --site mysite run-patch myapp.patches.v1_0.fix_something   # run one patch
bench --site mysite reload-doctype "Sales Order"      # reload a DocType from its JSON
bench --site mysite reload-doc selling doctype sales_order       # module, type, name
bench --site mysite export-fixtures --app myapp       # write fixtures declared in hooks.py
bench --site mysite trim-tables --dry-run             # list columns with no field (then run without --dry-run)
bench --site mysite add-database-index --doctype "Sales Order" --column customer
bench --site mysite describe-database-table --doctype "Sales Order"
```

## Cache and Search

```bash
bench --site mysite clear-cache                       # Redis cache for the site
bench --site mysite clear-website-cache               # cached website pages
bench --site mysite rebuild-global-search             # rebuild the awesomebar search index
```

## Configuration

```bash
bench --site mysite set-config key value              # site_config.json
bench set-config -g key value                         # common_site_config.json (all sites)
bench --site mysite set-config -p developer_mode 1    # -p parses the value (number, list, dict)
bench --site mysite show-config                       # effective configuration
bench --site mysite set-maintenance-mode on           # or: off
bench config dns_multitenant on                       # serve sites by hostname
bench config http_timeout 120                         # request timeout in seconds
```

## Users and Passwords

```bash
bench --site mysite add-user user@example.com --first-name Ada --add-role "Sales User"
bench --site mysite add-system-manager admin@example.com
bench --site mysite set-password user@example.com 'new-password'
bench --site mysite set-admin-password 'new-password'
bench --site mysite disable-user user@example.com
bench --site mysite destroy-all-sessions              # log everyone out
bench --site mysite reset-perms                       # reset DocType permissions to their defaults
```

Passwords given on the command line end up in shell history. Prefer setting them in the UI.

## Backup and Restore

```bash
bench --site mysite backup                            # database only
bench --site mysite backup --with-files               # + public and private files
bench --site mysite backup --with-files --compress
bench --site all backup                               # every site
bench backup-all-sites                                # same, as a bench command
bench --site mysite restore /path/to/database.sql.gz
bench --site mysite restore /path/to/database.sql.gz \
    --with-public-files /path/to/files.tar \
    --with-private-files /path/to/private-files.tar
bench --site mysite partial-restore /path/to/partial.sql.gz
```

Backups are written to `sites/mysite/private/backups/`.

## Tests

```bash
bench --site mysite set-config allow_tests true       # required once per test site
bench --site mysite run-tests --app myapp
bench --site mysite run-tests --doctype "Asset"
bench --site mysite run-tests --module myapp.tests.test_api
bench --site mysite run-tests --module myapp.tests.test_api --test test_create
bench --site mysite run-tests --app myapp --failfast
bench --site mysite run-tests --app myapp --coverage
```

Never run tests on a production site: they create and delete data.

## Background Jobs and Scheduler

```bash
bench doctor                                          # scheduler status and workers online
bench --site mysite show-pending-jobs
bench purge-jobs --site mysite                        # delete queued jobs: use with care
bench --site mysite enable-scheduler
bench --site mysite disable-scheduler
bench --site mysite scheduler pause                   # or: resume, enable, disable
bench --site mysite trigger-scheduler-event daily     # run an event's jobs now
bench worker --queue short                            # run a worker in the foreground
bench schedule                                        # run the scheduler in the foreground
```

## Data

```bash
bench --site mysite export-doc "Print Format" "My Format"       # one document to the app's files
bench --site mysite export-json "Customer Group" groups.json    # all records of a DocType
bench --site mysite export-csv "Customer Group" groups.csv      # Data Import template with data
bench --site mysite import-doc /path/to/doc-or-folder
bench --site mysite data-import --file customers.csv --doctype Customer --type Insert
bench --site mysite bulk-rename Item renames.csv                # CSV of old name, new name
```

## Translations

```bash
bench --site mysite get-untranslated de untranslated.txt --app myapp
bench --site mysite update-translations de untranslated.txt translated.txt --app myapp
bench --site mysite import-translations de /path/to/de.csv
bench generate-pot-file --app myapp                   # v15: gettext (PO/MO) workflow
bench create-po-file de --app myapp
bench compile-po-to-mo --app myapp
```

## Diagnostics

```bash
bench --site mysite start-recording                   # start the Recorder
bench --site mysite stop-recording
bench --site mysite ngrok --bind-tls                  # public tunnel to a development site
```

Logs are plain files in `frappe-bench/logs/`; read them with `tail -f logs/web.error.log`.

## Production

```bash
sudo bench setup production <bench-user>              # supervisor + nginx, linked and reloaded
bench setup supervisor                                # regenerate config/supervisor.conf
bench setup nginx                                     # regenerate config/nginx.conf
bench setup redis                                     # regenerate the Redis configs
sudo bench setup lets-encrypt mysite                  # TLS certificate (needs dns_multitenant)
bench setup add-domain example.com --site mysite      # extra domain for a site
bench setup backups                                   # cron: back up all sites every 6 hours
bench setup requirements                              # reinstall Python and Node dependencies
bench restart                                         # restart supervisor/systemd processes
bench disable-production                              # remove the production configuration
```

## Updating

```bash
bench update                                          # backup, pull, requirements, migrate, build, restart
bench update --pull                                   # only pull
bench update --requirements                           # only dependencies
bench update --patch                                  # only migrate all sites
bench update --build                                  # only build assets
bench update --apps myapp                             # limit the pull to named apps
bench update --no-backup                              # skip the backup (not on production)
bench update --reset                                  # git reset --hard to upstream: discards local commits
```

## Things That Are Not Commands

These appear in tutorials but do not exist:

| Not a command | Use instead |
|---------------|-------------|
| `bench stop` | Ctrl+C in the `bench start` terminal; `sudo supervisorctl stop all` in production |
| `bench --site x test` | `bench --site x run-tests` |
| `bench create-user` / `reset-password` | `add-user` / `set-password` |
| `bench get-config` | `show-config` |
| `bench setup ssl` | `setup lets-encrypt` |
| `bench setup backup` | `setup backups` |
| `bench apply-patch` | `run-patch` |
| `bench rebuild-search` | `rebuild-global-search` |
| `bench reset-permissions` | `reset-perms` |
| `bench logs` | read the files in `logs/` |
| `bench create-doctype` / `delete-doctype` | create DocTypes in the desk (developer mode); delete them there too |
| `bench export-db` / `import-db` | `backup` / `restore` |
