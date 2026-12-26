# Chapter 41: Mobile Development

## Learning Objectives

By the end of this chapter you will be able to:

- Decide whether you need a mobile app at all, or whether Desk on a phone is enough
- Authenticate a mobile client against Frappe correctly
- Read, create and upload from a mobile client through the REST API
- Add the server-side pieces a mobile client needs: CORS and purpose-built endpoints

Endpoints and behaviour were checked against Frappe `version-15`.

## 41.1 What Frappe already gives you

- **Desk is responsive.** Forms, lists and reports work in a phone browser without any work from you. For occasional mobile use by office staff this is often enough.
- **Every DocType has a REST API.** `/api/resource/<DocType>` supports list, read, create, update and delete, and enforces the same permissions as Desk.
- **Any whitelisted Python function is an endpoint** at `/api/method/<dotted.path>`.
- **Three ways to authenticate:** session cookie, API key and secret, and OAuth 2 bearer tokens (Frappe is an OAuth 2 provider).
- **Portal pages and custom single-page apps** can be served from your own app (see the SPA section in Chapter 35).

Build a separate mobile client only when you need something these do not give: a task-focused screen for field staff, device features such as the camera, or work that must continue without a connection.

| Approach | Good for | Cost |
| --- | --- | --- |
| Desk in the mobile browser | Occasional use, full functionality | None |
| Web app / PWA served from your Frappe app | A few focused screens, same login as Desk | Front-end build; offline support is your own work |
| Native or cross-platform app | Heavy daily field use, camera, background location | Separate codebase, app-store releases, token handling |

## 41.2 Authentication

### Session cookie (web apps on the same site)

```http
POST /api/method/login
Content-Type: application/json

{"usr": "user@example.com", "pwd": "the-password"}
```

On success the response body is `{"message": "Logged In", "home_page": "...", "full_name": "..."}` and the session id is set in the `sid` cookie. The response does **not** contain API keys. A browser sends the cookie back automatically; this is the right choice for a web app or PWA served from the same site.

### API key and secret (server-to-server, internal tools)

A System Manager generates a key pair for a user on the User form (*API Access > Generate Keys*). The client then sends:

```http
Authorization: token <api_key>:<api_secret>
```

The secret is shown once and gives the full rights of that user until it is regenerated. It suits integrations and devices you control. It is a poor fit for an app distributed to many users, because each user's long-lived secret would have to be typed into or delivered to their phone.

### OAuth 2 (apps distributed to users)

Create an **OAuth Client** in Desk with the app's redirect URI. The app opens the authorization URL in the system browser, the user logs in and approves, and the app exchanges the returned code for tokens:

- Authorize: `/api/method/frappe.integrations.oauth2.authorize`
- Token: `/api/method/frappe.integrations.oauth2.get_token`
- Revoke: `/api/method/frappe.integrations.oauth2.revoke_token`

Requests then carry `Authorization: Bearer <access_token>`. The user's password never passes through your app, and access can be revoked per client.

### Storing credentials on the device

Keep tokens in the platform's secure storage (iOS Keychain, Android Keystore) through your framework's secure-storage library. Do not put tokens or API secrets in plain key-value storage such as React Native's `AsyncStorage`, and never embed a shared API secret in the app bundle.

## 41.3 A small API client

This client works in a browser, in React Native and in Node, because it only uses `fetch`. Pass it the value of the `Authorization` header you obtained in 41.2.

```javascript
export class FrappeClient {
    constructor(baseURL, authorization) {
        this.baseURL = baseURL.replace(/\/$/, "");
        this.authorization = authorization; // "Bearer <token>" or "token <key>:<secret>"
    }

    async request(path, { method = "GET", params, body } = {}) {
        const url = new URL(this.baseURL + path);
        for (const [key, value] of Object.entries(params || {})) {
            url.searchParams.set(key, typeof value === "string" ? value : JSON.stringify(value));
        }

        const response = await fetch(url.toString(), {
            method,
            headers: {
                Accept: "application/json",
                Authorization: this.authorization,
                ...(body ? { "Content-Type": "application/json" } : {}),
            },
            body: body ? JSON.stringify(body) : undefined,
        });

        if (!response.ok) {
            throw new Error(`${method} ${path} failed with HTTP ${response.status}`);
        }
        return response.json();
    }

    async getList(doctype, { fields = ["name"], filters = [], limit = 20, start = 0 } = {}) {
        const result = await this.request(`/api/resource/${encodeURIComponent(doctype)}`, {
            params: { fields, filters, limit_page_length: limit, limit_start: start },
        });
        return result.data;
    }

    async getDoc(doctype, name) {
        const result = await this.request(
            `/api/resource/${encodeURIComponent(doctype)}/${encodeURIComponent(name)}`
        );
        return result.data;
    }

    async createDoc(doctype, doc) {
        const result = await this.request(`/api/resource/${encodeURIComponent(doctype)}`, {
            method: "POST",
            body: doc,
        });
        return result.data;
    }

    async call(method, args = {}) {
        const result = await this.request(`/api/method/${method}`, { method: "POST", body: args });
        return result.message;
    }

    // `file` is a File/Blob in a browser, or { uri, name, type } in React Native
    async uploadFile(file, { doctype, docname, fieldname, isPrivate = true } = {}) {
        const form = new FormData();
        form.append("file", file);
        form.append("is_private", isPrivate ? "1" : "0");
        if (doctype) form.append("doctype", doctype);
        if (docname) form.append("docname", docname);
        if (fieldname) form.append("fieldname", fieldname);

        // Do not set Content-Type here: fetch adds the multipart boundary itself.
        const response = await fetch(`${this.baseURL}/api/method/upload_file`, {
            method: "POST",
            headers: { Authorization: this.authorization },
            body: form,
        });
        if (!response.ok) {
            throw new Error(`Upload failed with HTTP ${response.status}`);
        }
        return (await response.json()).message;
    }
}
```

Usage:

```javascript
const client = new FrappeClient("https://erp.example.com", `Bearer ${accessToken}`);

const orders = await client.getList("Sales Order", {
    fields: ["name", "customer", "transaction_date", "grand_total", "status"],
    filters: [["docstatus", "=", 1]],
    limit: 20,
});
```

Things that follow from how the REST API works:

- A list returns only `name` unless you ask for `fields`, and 20 rows unless you set `limit_page_length`.
- Permissions are those of the authenticated user. An HTTP 403 means the user may not do that, not that the client is broken.
- Creating a document through `/api/resource` runs the same validation as Desk; show the server's error message to the user instead of a generic one.

## 41.4 Server-side pieces

### CORS

A native app is not subject to browser CORS rules. A web app served from a **different origin** than the Frappe site is. Allow that origin in the site config:

```bash
bench --site erp.example.com set-config allow_cors "https://app.example.com"
```

Use `"*"` only for public, unauthenticated data.

### Purpose-built endpoints

A mobile screen often needs data from several DocTypes. One whitelisted method that returns exactly what the screen needs saves round trips and battery, and keeps business rules on the server:

```python
import frappe


@frappe.whitelist(methods=["GET"])
def my_open_orders():
    """Open Sales Orders the current user is allowed to see."""
    return frappe.get_list(
        "Sales Order",
        filters={"docstatus": 1, "status": ["in", ["To Deliver and Bill", "To Deliver"]]},
        fields=["name", "customer", "delivery_date", "grand_total"],
        order_by="delivery_date asc",
        limit_page_length=50,
    )
```

`frappe.get_list` applies the caller's permissions; `frappe.get_all` would not.

## 41.5 Offline work

Frappe has no built-in offline synchronisation. If the app must work without a connection, you design it:

- Keep a local queue of actions the user took while offline, each with a client-generated unique id.
- When the connection returns, send them in order to a whitelisted method that is **idempotent**: it stores the client id on the created document (a unique custom field) and returns the existing document if that id was already processed. This makes retries safe.
- Decide per DocType what happens when the server copy changed in the meantime. For most business documents the safe rule is to reject the stale update and show the user the current version.
- Cache reference data (items, customers) read-only, and refresh it using `modified` as a filter to fetch only what changed.

Keep the offline scope small. Every DocType you allow offline edits on adds conflict cases you must test.

## Summary

- Start with Desk on mobile and the REST API; add a custom client only for a clear need.
- `/api/method/login` gives a session cookie, not API keys. Use OAuth 2 for apps handed to users, and store tokens in secure storage.
- Put business rules in whitelisted server methods that use `frappe.get_list` and permission checks, so every client gets the same behaviour.

## Exercises

Try each exercise yourself first, then compare with the [solutions](SOLUTIONS.md).

1. **Starting state:** a site with ERPNext and a user with the Sales User role and an API key pair. **Task:** with `curl` or the client above, list the user's five most recent Sales Orders with customer and grand total. **Done when:** the request returns HTTP 200 with those fields, and the same request with a wrong secret returns HTTP 401.
2. **Starting state:** the `my_open_orders` method above in your app. **Task:** call it as two users with different User Permissions on Company. **Done when:** each user receives only their own company's orders without any change to the method.
3. **Starting state:** a custom DocType `Site Visit` with a unique `client_id` field. **Task:** write a whitelisted `submit_visit` method that is idempotent on `client_id`. **Done when:** calling it twice with the same payload creates exactly one document and both calls return its name.
