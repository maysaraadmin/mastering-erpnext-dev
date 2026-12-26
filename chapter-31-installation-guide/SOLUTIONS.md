# Chapter 31: Exercise Solutions

Try each [exercise](README.md) first.

## Exercise 1: Install a v15 Bench with ERPNext

Follow the chapter for your platform. For a native installation, the commands after the packages are:

```bash
bench init --frappe-branch version-15 frappe-bench
cd frappe-bench
bench new-site dev.localhost
bench get-app --branch version-15 erpnext
bench --site dev.localhost install-app erpnext
bench use dev.localhost
bench start
```

```bash
bench version                 # frappe 15.x.x and erpnext 15.x.x
wkhtmltopdf --version         # ... (with patched qt)
```

| Symptom | Fix |
|---|---|
| `wkhtmltopdf` does not say "with patched qt" | Ubuntu's own package is installed. Remove it and install the `.deb` from the chapter |
| `bench version` shows a `16.x` or `develop` app | The branch was not given. Run `bench switch-to-branch version-15 frappe erpnext`, then `bench update --requirements` and `bench --site dev.localhost migrate` |
| "Access denied for user 'root'" in `new-site` | Set a password for MariaDB's root user with `sudo mysql_secure_installation` |

## Exercise 2: Create an App with One DocType

```bash
bench new-app library_app
bench --site dev.localhost install-app library_app
bench set-config -g developer_mode 1
bench --site dev.localhost clear-cache
```

Restart `bench start`. In the desk, create a DocType with the module **Library App** and **Custom?** unticked, then look at the result:

```bash
git -C apps/library_app status --short
```

You should see `library_app/library_app/doctype/<name>/`, with the `.json`, `.py` and `.js` files inside. If nothing appears, see Exercise 2.2 in the [Chapter 2 solutions](../chapter-02-dev-environment/SOLUTIONS.md).

## Exercise 3: Switch to Production

```bash
sudo env "PATH=$PATH" bench setup production <user>
bench config dns_multitenant on
bench setup nginx
sudo service nginx reload
sudo supervisorctl status
sudo reboot
```

After the reboot, do not start anything by hand:

```bash
curl -s -H "Host: dev.localhost" http://<server-ip>/api/method/ping     # {"message":"pong"}
```

Two things make this work: supervisor starts the bench processes, and systemd starts supervisor, nginx, MariaDB and Redis. If the site does not answer, `systemctl is-enabled supervisor nginx mariadb` shows which one does not start at boot. The [Chapter 17 solutions](../chapter-17-production-pipeline/SOLUTIONS.md) list more symptoms.
