# Chapter 2: Exercise Solutions

Try each [exercise](README.md) first, then check your steps against these.

## Exercise 2.1: Complete Bench Setup

Do steps 1 to 10 of section 2.9. Then, inside `frappe-bench`:

```bash
bench new-site dev.local
bench get-app --branch version-15 erpnext
bench --site dev.local install-app erpnext
bench --site dev.local add-to-hosts
bench --site dev.local list-apps      # frappe and erpnext
bench start
```

Open `http://dev.local:8000` and log in as `Administrator` with the password you typed in `new-site`.

| Symptom | Cause and fix |
|---|---|
| `install-app` cannot reach Redis | Bench's own Redis servers are not running. Keep `bench start` open in a second terminal |
| `dev.local` does not resolve | The hosts entry is missing. On WSL the browser runs on Windows, so also add `127.0.0.1 dev.local` to `C:\Windows\System32\drivers\etc\hosts` |
| The browser shows a different site | The host name selects the site. Use `dev.local`, not `localhost` |

## Exercise 2.2: App Development Workflow

```bash
bench new-app library_app
bench --site dev.local install-app library_app
```

`new-app` creates the Git repository and the first commit for you.

In the desk on `dev.local`, create a DocType: choose the module **Library App**, leave **Custom?** unticked, add a Data field and save. Developer mode writes the files into the app, so now commit them:

```bash
cd apps/library_app
git status --short          # shows the new doctype folder
git add .
git commit -m "feat: add Library Member DocType"
git show --stat             # must list library_member.json

cd ../..
bench --site test.local install-app library_app
```

Open the list at `http://test.local:8000/app/library-member`.

If `git status` shows nothing, the DocType was saved as **Custom** or developer mode was off, so it exists only in the database of `dev.local`. If the app was already installed on `test.local`, run `bench --site test.local migrate` instead.

## Exercise 2.3: VS Code Configuration

1. The debugger replaces the web process, so two servers must not compete for port 8000. Comment out the `web:` line in the `Procfile` and run `bench start` for the rest (Redis, workers, watcher).
2. Start **Bench Web** from the Run and Debug panel.
3. Set a breakpoint inside `validate`, on a line that runs code, not on the `def` line.
4. Save a document of that type in the browser. VS Code stops; look at `self` in the Variables panel, or type `self.as_dict()` in the Debug Console.
5. For the browser side, put `debugger;` in a client script, open the developer tools **first**, then reload the form.

| Symptom | Cause and fix |
|---|---|
| The breakpoint stays grey or is never hit | Another web server answered the request. Check step 1 |
| It stops once, then never again | The auto-reloader restarted the process. Use `--noreload` in the launch configuration |
| `debugger;` is ignored | The developer tools were closed, or the browser still has the old script. Run `bench --site dev.local clear-cache` and reload |

Put the `web:` line back when you are done.
