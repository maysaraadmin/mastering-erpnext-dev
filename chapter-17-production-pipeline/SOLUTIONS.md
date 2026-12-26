# Chapter 17: Exercise Solutions

Try each [exercise](README.md) first. Work on a virtual machine that you can throw away, and take a snapshot before each exercise.

## Exercise 17.1: Production Environment Setup

```bash
cd ~/frappe-bench
sudo env "PATH=$PATH" bench setup production <bench-user>
bench --site <site> enable-scheduler

bench config dns_multitenant on
bench setup add-domain --site <site> <your-domain>
bench setup nginx
sudo service nginx reload

sudo apt-get install -y certbot
sudo env "PATH=$PATH" bench setup lets-encrypt <site> --custom-domain <your-domain>
```

If the site's name is already the domain, skip `add-domain` and `--custom-domain`.

| Check | Expected |
|---|---|
| `sudo supervisorctl status` | Every line shows `RUNNING` |
| `bench doctor` | `Workers online:` is greater than 0 |
| `curl https://<your-domain>/api/method/ping` | `{"message":"pong"}` |
| Realtime | Open the ToDo list in two browsers. A ToDo created in one appears in the other |

| Symptom | Where to look |
|---|---|
| 502 Bad Gateway | gunicorn is not running: `logs/web.error.log` |
| 403 for `/assets` | nginx cannot enter the home directory: `chmod o+x /home/<bench-user>` |
| "Site does not exist" | The host name matches no site: check `dns_multitenant` and `add-domain` |
| Realtime does not work | `logs/node-socketio.error.log`, and the `/socket.io` requests in the browser's network tab |
| Let's Encrypt fails | DNS does not point to this server yet, or port 80 is closed |

## Exercise 17.2: Security Hardening

Keep your first SSH session open until the end.

```bash
# 1. From your workstation: install the key and prove that it works
ssh-copy-id <user>@<server>
ssh -o PasswordAuthentication=no <user>@<server> true && echo "key works"

# 2. On the server: only now switch passwords off
printf 'PasswordAuthentication no\nPermitRootLogin no\n' | sudo tee /etc/ssh/sshd_config.d/00-hardening.conf
sudo sshd -t && sudo systemctl reload ssh

# 3. Firewall: allow SSH first, then enable
sudo ufw allow 22/tcp
sudo ufw allow 80/tcp
sudo ufw allow 443/tcp
sudo ufw enable

# 4. Secrets
chmod 600 sites/<site>/site_config.json sites/common_site_config.json
```

Check from another machine:

```bash
ssh -o PubkeyAuthentication=no <user>@<server>          # Permission denied (publickey)
nmap -Pn -p 22,80,443,3306,8000,9000,11000,13000 <server>   # only 22, 80 and 443 are open
```

The file is named `00-…` because sshd uses the *first* value it reads. Some cloud images ship a `50-cloud-init.conf` that allows passwords, and it would win over a file with a later name. `sudo sshd -T | grep passwordauthentication` prints the value that is really in effect.

For the last criterion, call the endpoint with the API key of a user who is not a System Manager. The response must be HTTP 403:

```bash
curl -s -o /dev/null -w "%{http_code}\n" -H "Authorization: token <key>:<secret>" \
  https://<your-domain>/api/method/<app>.<module>.health_check.detailed_health_check
```

## Exercise 17.3: Backup and Recovery

```bash
# On the production server
bench --site <site> backup --with-files --compress
ls -1t sites/<site>/private/backups | head -4      # database, files, private files, site config
grep encryption_key sites/<site>/site_config.json  # treat it like a password

# From the second server: fetch the four files
mkdir -p ~/restore
rsync -av "<user>@<server>:frappe-bench/sites/<site>/private/backups/<timestamp>-*" ~/restore/

# On the second server, which must have the same apps in the same major version
time bench --site <new-site> restore ~/restore/<timestamp>-<site>-database.sql.gz \
    --with-public-files ~/restore/<timestamp>-<site>-files.tgz \
    --with-private-files ~/restore/<timestamp>-<site>-private-files.tgz
bench --site <new-site> set-config encryption_key "<value from production>"
bench --site <new-site> migrate
bench --site <new-site> clear-cache
```

Then log in **with a password from production** (the user table was restored too), open a document and download the private attachment.

An example of the notes to keep:

```text
Restore test 2024-05-14, database 1.2 GB, files 4 GB
1. Copy backup from off-site storage     12 min
2. bench restore (database and files)    18 min
3. Set encryption_key, migrate            4 min
4. Log in, open invoice, open attachment  3 min
Total: 37 min. Data lost: everything since the last backup (up to 6 h).
```

Those two numbers are what the business needs to know: how long recovery takes, and how much work is lost.

Do not copy the whole `site_config.json`. The new site has its own `db_name` and `db_password`. Before you connect a copy of production to the internet, disable its email accounts and its scheduler, or it will send real emails.
