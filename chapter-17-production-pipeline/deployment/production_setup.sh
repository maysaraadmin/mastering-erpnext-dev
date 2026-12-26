#!/bin/bash
# Production setup for a single-server Frappe/ERPNext v15 bench on Ubuntu 22.04/24.04.
# Chapter 17: Production Pipeline
#
# Run as the non-root user that will own the bench (it must be allowed to use sudo):
#
#   bash production_setup.sh install  <site-name>
#   bash production_setup.sh backup   <site-name>
#   bash production_setup.sh rollback <site-name> <database-backup.sql.gz> [public-files.tar] [private-files.tar]
#
# Prerequisite for "install": the MariaDB root password is set
# (run `sudo mariadb-secure-installation` once after MariaDB is installed, or let this
# script stop after installing packages, set it, and run the script again).
#
# This script is a readable reference for the supported flow, not a replacement for
# testing on a staging server. Read it before you run it.

set -euo pipefail

BENCH_DIR="${BENCH_DIR:-$HOME/frappe-bench}"
FRAPPE_BRANCH="${FRAPPE_BRANCH:-version-15}"
SSH_PORT="${SSH_PORT:-22}"

# pipx installs bench into ~/.local/bin
export PATH="$HOME/.local/bin:$PATH"

usage() {
	sed -n '5,9p' "$0" | sed 's/^# \{0,1\}//'
	exit 1
}

require_not_root() {
	if [ "$(id -u)" -eq 0 ]; then
		echo "Run this as the bench user, not as root." >&2
		exit 1
	fi
}

install_packages() {
	sudo apt-get update
	sudo apt-get install -y \
		git curl wget cron \
		python3-dev python3-venv python3-pip pipx \
		build-essential pkg-config libmariadb-dev \
		mariadb-server mariadb-client \
		redis-server \
		nginx supervisor fail2ban ansible \
		xvfb libfontconfig fontconfig xfonts-75dpi xfonts-base

	# Frappe v15 needs Python 3.11 or newer. Ubuntu 22.04 defaults to 3.10 but also packages 3.11.
	if ! python3 -c 'import sys; sys.exit(sys.version_info < (3, 11))'; then
		sudo apt-get install -y python3.11 python3.11-dev python3.11-venv
	fi

	# Ubuntu's own wkhtmltopdf lacks the patched Qt: PDFs would lose headers and footers.
	if ! wkhtmltopdf --version 2>/dev/null | grep -q "patched qt"; then
		local deb="wkhtmltox_0.12.6.1-3.jammy_$(dpkg --print-architecture).deb"
		wget -qO "/tmp/$deb" "https://github.com/wkhtmltopdf/packaging/releases/download/0.12.6.1-3/$deb"
		sudo apt-get install -y "/tmp/$deb"
	fi

	# Node.js 18 and yarn (Frappe v15)
	if ! command -v node >/dev/null; then
		curl -fsSL https://deb.nodesource.com/setup_18.x | sudo -E bash -
		sudo apt-get install -y nodejs
	fi
	command -v yarn >/dev/null || sudo npm install -g yarn

	command -v bench >/dev/null || pipx install frappe-bench
}

configure_mariadb() {
	# Frappe needs utf8mb4. The file name sorts after the distribution defaults.
	sudo tee /etc/mysql/mariadb.conf.d/99-frappe.cnf >/dev/null <<'EOF'
[mysqld]
character-set-client-handshake = FALSE
character-set-server = utf8mb4
collation-server = utf8mb4_unicode_ci

[mysql]
default-character-set = utf8mb4
EOF
	sudo systemctl restart mariadb
}

install_site() {
	local site="$1"

	require_not_root
	install_packages
	configure_mariadb

	if [ ! -d "$BENCH_DIR" ]; then
		bench init --frappe-branch "$FRAPPE_BRANCH" \
			--python "$(command -v python3.11 || command -v python3)" "$BENCH_DIR"
	fi
	cd "$BENCH_DIR"

	[ -d apps/erpnext ] || bench get-app --branch "$FRAPPE_BRANCH" erpnext

	if [ ! -d "sites/$site" ]; then
		# No passwords on the command line: bench prompts for the MariaDB root
		# password and for the new Administrator password.
		bench new-site "$site"
		bench --site "$site" install-app erpnext
	fi
	bench --site "$site" enable-scheduler

	# Generates and links the supervisor and nginx configuration, then reloads both.
	# sudo does not keep ~/.local/bin on PATH, so pass it explicitly.
	sudo env "PATH=$PATH" bench setup production "$USER"

	# Backups of all sites every 6 hours, from the bench user's crontab.
	bench setup backups

	# Firewall: allow first, enable last. If SSH listens on another port,
	# set SSH_PORT before running, or you will lock yourself out.
	sudo ufw allow "$SSH_PORT/tcp"
	sudo ufw allow 80/tcp
	sudo ufw allow 443/tcp
	sudo ufw --force enable

	cat <<EOF

=== Production setup complete: $site ===

Next steps (need DNS for $site pointing at this server):
  cd $BENCH_DIR
  bench config dns_multitenant on
  sudo env "PATH=\$PATH" bench setup lets-encrypt $site

Keep the Administrator password you just entered in your password manager.
It is not stored in readable form anywhere on the server.
EOF
}

backup_site() {
	local site="$1"

	cd "$BENCH_DIR"
	# Database, public and private files, and a copy of site_config.json
	# (which holds the encryption_key needed to read Password fields).
	bench --site "$site" backup --with-files --compress
	echo "Backup written to $BENCH_DIR/sites/$site/private/backups"
	echo "Copy it off this server; a backup on the same disk is not a backup."
}

rollback_site() {
	local site="$1" database="$2" public_files="${3:-}" private_files="${4:-}"

	if [ ! -f "$database" ]; then
		echo "Database backup not found: $database" >&2
		exit 1
	fi

	cd "$BENCH_DIR"
	local args=()
	[ -n "$public_files" ] && args+=(--with-public-files "$public_files")
	[ -n "$private_files" ] && args+=(--with-private-files "$private_files")

	bench --site "$site" set-maintenance-mode on

	# Check out the app versions that were running when the backup was taken
	# BEFORE restoring, for example:
	#   git -C apps/erpnext checkout <previous-tag>
	#   bench setup requirements && bench build
	# A database restored under newer code may be migrated forward again.

	# Prompts for the MariaDB root password.
	bench --site "$site" restore "$database" "${args[@]}"
	bench --site "$site" migrate
	bench restart

	bench --site "$site" set-maintenance-mode off
	echo "=== Rollback complete for $site ==="
}

case "${1:-}" in
	install)
		[ $# -eq 2 ] || usage
		install_site "$2"
		;;
	backup)
		[ $# -eq 2 ] || usage
		backup_site "$2"
		;;
	rollback)
		[ $# -ge 3 ] || usage
		rollback_site "$2" "$3" "${4:-}" "${5:-}"
		;;
	*)
		usage
		;;
esac

# -----------------------------------------------------------------------------
# Updating a production bench
# -----------------------------------------------------------------------------
# `bench update` backs up every site, pulls every app, installs requirements,
# builds assets, runs migrations and restarts the services. Users see downtime
# while it runs. Before running it on production:
#
#   1. Restore last night's production backup on a staging bench and run the
#      same update there first.
#   2. Read the release notes of every app that will change.
#   3. Schedule the update outside working hours and announce it.
#   4. Keep the backup that `bench update` takes until the update is verified.
