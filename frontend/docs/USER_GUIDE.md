# User Guide

## Getting Started

### Create an Account
1. Go to the Agent Manager home page and click **Sign In**.
2. Click **Create Account**, enter your email, username, and a strong password (8+ chars, upper + lower + digit).
3. You will receive a JWT token on success — the app stores it automatically.

### Browse & Search Agents
- Use the **search bar** to find agents by name or description.
- Filter by **Category** (Productivity, Debugging, Testing, …) or sort by Newest / Most Popular / Name A–Z.
- Click an agent card to view its full detail page.

---

## Installing an Agent

### Global Installation
Installs the agent into your VS Code user profile so it is available in every project.

1. Open the agent's detail page.
2. Click **Install** → choose **Global**.
3. Copy the generated shell script and run it in your terminal, or follow the on-screen instructions.

### Project Installation
Installs the agent only in the current workspace.

1. Open the agent's detail page.
2. Click **Install** → choose **Project**.
3. Run the generated script from your project root.

---

## Creating an Agent

> You must be signed in to create agents.

1. Click **My Agents** in the navigation bar.
2. Click **+ Upload Agent**.
3. Fill in:
   - **Agent Name** (required) — alphanumeric, spaces and hyphens allowed.
   - **Category** — select from the dropdown.
   - **Agent File** (required) — your `agent.md` (max 5 MB).
   - **Skills File** (optional) — a `skills.md` describing available skills.
   - **Repository URL** (optional) — link to source code.
4. Click **Upload & Analyse**.  
   The system will run AI analysis (OpenAI GPT-4) to auto-generate the agent's description and manual.  
   This takes a few seconds.

---

## Managing Your Agents

From the **My Agents** page:
- **Edit** — update name, category, description, or repository URL.
- **Delete** — soft-deletes the agent (removed from discovery; data preserved).

---

## Version Management

Each file upload creates a new version (`1.0.0`, `1.0.1`, `1.1.0`, …).

To **roll back** to a previous version:
1. Open the agent's detail page.
2. In the **Version History** table, click **Rollback** next to the desired version.
3. Confirm the action. The selected version becomes active immediately.

---

## Liking & Sharing

- **Like** — click ♡ Like on any agent detail page to add it to your favourites.
- **My Favorites** — browse your liked agents at `/api/users/me/favorites`.
- **Share** — click Share to send an email to a colleague with a personalized message.

---

## Email Sign-Up

If the platform has SendGrid configured, you will receive transactional emails for:
- Agent publish confirmations
- Share notifications
- Version rollback alerts

---

## Rate Limits

| Action              | Limit                 |
|---------------------|-----------------------|
| Search / browse     | 1 000 requests / hour |
| Install an agent    | 100 installs / hour   |
| Upload / create     | 20 uploads / day      |
