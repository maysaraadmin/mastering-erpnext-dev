# Quick Start Guide

## Mastering ERPNext Development

This guide helps you quickly set up and explore the three complete applications included in this book.

---

## Prerequisites

- A working Frappe v15 bench with a site that has ERPNext installed
- The versions that v15 needs: Python 3.10 or newer (3.11 or newer on the current `version-15` branch), Node.js 18 or newer, MariaDB 10.6 or newer

If you don't have a bench yet, follow Chapter 2 (short) or Chapter 31 (full) first.

---

## Quick Installation

### 1. Clone the Repository

```bash
git clone https://github.com/maysaraadmin/mastering-erpnext-dev.git
cd mastering-erpnext-dev
```

### 2. Install the Three Apps

Each project has its own README with the exact install commands and prerequisites. Follow them in this order:

1. `projects/asset_management/README.md`
2. `projects/production_planning/README.md`
3. `projects/vendor_portal/README.md`

After installing, run the migrations once:

```bash
cd ~/frappe-bench
bench --site your-site.local migrate
```

### 3. Start the Server

```bash
bench start
```

Open your site in the browser (for a site named `your-site.local`, run `bench use your-site.local` first and visit `http://localhost:8000`).

---

## Explore the Apps

### Asset Management System

**Access:** Desk > Asset Management

**Try This:**
1. Create a Tracked Asset Category (e.g., "Laptops")
2. Create a Tracked Asset with purchase details and submit it
3. Assign the asset to an employee with an Asset Assignment
4. Schedule maintenance
5. Run the Asset Utilization Report

### Production Planning Tool

**Access:** Desk > Production Planning

**Try This:**
1. Create an Item with a submitted, default BOM
2. Submit a Sales Order for that item
3. Open the draft Production Schedule that was created from it
4. Submit the schedule to create draft Work Orders

### Vendor Portal

**Access:** REST API endpoints. The endpoints, their parameters and how a vendor authenticates are documented in `projects/vendor_portal/README.md`.

---

## Code Examples

### Explore JavaScript Examples (Chapter 7)

```bash
cd chapter-07-client-side-mastery/client_scripts/
ls -la
# form_events.js - Form lifecycle events
# custom_dialogs.js - Dialog patterns
# dynamic_ui.js - Dynamic UI manipulation
# api_calls.js - API call patterns
# field_validation.js - Validation logic
```

### Explore Python Examples (Chapter 8)

```bash
cd chapter-08-server-script-hooks/
ls -la hooks_examples/
ls -la scheduler_jobs/
ls -la background_jobs/
```

### Run Tests (Chapter 15)

```bash
# Allow tests on this site (use a development site)
bench --site your-site.local set-config allow_tests true

# Run all tests
bench --site your-site.local run-tests --app asset_management_app

# Run one test file
bench --site your-site.local run-tests --module asset_management_app.asset_management.tests.test_assignment_flow
```

---

## Common Tasks

### Enable Scheduler (for automated tasks)

```bash
bench --site your-site.local enable-scheduler
```

### View Logs

While `bench start` is running, requests and errors are printed in that terminal. Tracebacks of failed requests and background jobs are also stored in the **Error Log** list in Desk.

On a production bench the process logs are in the bench's `logs/` folder:

```bash
tail -f ~/frappe-bench/logs/web.error.log
tail -f ~/frappe-bench/logs/worker.error.log
```

### Clear Cache

```bash
bench --site your-site.local clear-cache
```

### Rebuild Assets

```bash
bench build
```

---

## Learning Path

### Beginner (Weeks 1-2)
1. Read Chapters 1-3 (Foundation)
2. Set up development environment
3. Explore the Asset Management app
4. Modify JavaScript examples in Chapter 7

### Intermediate (Weeks 3-4)
1. Read Chapters 4-7 (Core Development)
2. Study Asset Management app code
3. Create custom fields and modifications
4. Write your own client scripts

### Advanced (Weeks 5-6)
1. Read Chapters 8-10 (Business Logic)
2. Study Production Planning app
3. Implement custom hooks and schedulers
4. Create custom reports

### Expert (Weeks 7-8)
1. Read the three project chapters and the production chapters (17, 37 and 44)
2. Study Vendor Portal app
3. Build your own custom app
4. Deploy to production

---

## Troubleshooting

### App not showing in desk
```bash
bench --site your-site.local clear-cache
bench build
```

### Migration errors

Read the first traceback: it names the patch or DocType that failed. Fix that cause and run the migration again:

```bash
bench --site your-site.local migrate
```

Do not skip failing patches; later patches depend on them.

### Permission errors

Open your User record in Desk and add the roles the app needs (for example "Asset Manager" or "Manufacturing Manager") in the Roles section. To make a user a System Manager from the command line:

```bash
bench --site your-site.local add-system-manager your@email.com
```

### API authentication issues
- Check the Authorization header format described in `projects/vendor_portal/README.md`
- Check that an active Vendor record is linked to the user behind the credentials; no ERPNext role is needed

---

## Next Steps

1. **Read the Book:** Start with Chapter 1 and work through sequentially
2. **Explore Code:** Study the three apps in the `projects/` directory
3. **Experiment:** Modify examples and see what happens
4. **Build:** Create your own custom app using the patterns learned
5. **Deploy:** Use Chapter 17 guides to deploy to production

---

## Resources

- **Official Docs:** https://docs.frappe.io/framework
- **Community Forum:** https://discuss.frappe.io
- **GitHub:** https://github.com/frappe
- **Book Repository:** https://github.com/maysaraadmin/mastering-erpnext-dev

---

## Support

- **Issues:** Open a GitHub issue
- **Questions:** Ask on Frappe Forum
- **Contributions:** See CONTRIBUTING.md

---

**Happy Coding!** 🚀

Start with the Asset Management app - it's the most complete and easiest to understand!

