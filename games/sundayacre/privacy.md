# Privacy Policy: Sunday Acre

**Effective date:** 2026-12-09
**Last updated:** 2026-12-19 (the game was renamed from Harvest Haven to Sunday Acre; nothing else changed)
**Developer ("we"):** an individual (not a company)
**Contact:** privacy.eating191@simplelogin.com

Sunday Acre ("the app") is a single-player farming game for Android. This policy explains what happens to information when you use it.

The short version:
- **Without an account** (the default), we do not collect, store, share or sell any personal data. Everything stays on your device.
- **With the optional account and cloud save** (version 3.2.0 and later), we store a keyed hash of your email (never the email itself), your farm **encrypted on your phone before upload**, and a few dates. Nobody else can read your farm, not even us, as long as your password is strong and only you know it. Section 3 has the details.
- There are no ads, no purchases, no analytics and no tracking, with or without an account.

## 1. Information we collect
**Without an account: none.** The app:
- needs **no account or login** to play; the account is optional (section 3);
- shows **no ads** and contains **no advertising SDK**;
- has **no in-app purchases**;
- contains **no analytics, crash-reporting, tracking or attribution SDK**;
- uses the internet without an account **only** when you tap ⚙️ → About → *Check for updates* (version 3.1.0 and later). The app then asks Sunday Acre's download server, run by a hosting provider, for the newest version and, if you tap Download, downloads it. Nothing about you or your farm is sent; like any website visit, the download server sees your IP address and a generic app name. It never checks on its own or in the background. Its only Android permissions are internet (for that check and download, and for cloud save if you sign in) and "install apps" (to hand the update to Android's installer);
- does not access your contacts, location, camera, microphone, photos, files outside its own storage, or device identifiers such as the advertising ID.

**With an account:** only what section 3 lists.

## 2. Information stored on your device
To save your game, the app writes your farm progress (coins, crops, buildings, settings and similar game data) to its **private app storage** on your device. Other apps cannot read it. We cannot access it either.

From version 2.2 the app also keeps a short **error log** in the same private storage: the last 50 technical error messages the app ran into (the message, when it happened, the app version). It contains no personal data, it is never sent anywhere, and you can view, copy or clear it under ⚙️ Settings → About → Error log. Copying it to include in a bug report is your choice; the copied text also names the platform, the Godot version and, on Android, the phone model, so a bug can be reproduced. These details are added only when you copy and are never stored or sent by the app.

If you previously used version 1.x, version 2.x reads your 1.x game save once from the app's own private storage on first start and copies it into its new save. The 1.x data is not changed or sent anywhere.

If you use cloud save (section 3), the app also keeps these files on your phone:
- cloud.json (in the app's private storage): your account id, your email (shown on the Account page, never sent anywhere except when you sign in), whether you passed the age question (not your birth month or year), and sync counters. It holds no password, key or token.
- secrets.json (in the app's **cache**, which Android leaves out of device backups): your sign-in tokens and the key that unlocks your farm. It is deleted when you sign out or delete your account.
- **Kept copies** (cloud-kept/, the newest five of each side): when this phone and the cloud have different farms, the one you don't keep is saved here so you can restore it.
- The recovery code and the account export are **never** written to the app's private storage. **💾 Save as file** and **Export account data** open Android's file picker, and the file goes only where you choose (for example Downloads or a cloud folder you pick), so it is not part of the app's device backup. Whoever can open that file can use the recovery code, so keep it somewhere private.

## 3. Optional account and cloud save (3.2.0 and later)
Creating an account is optional. The game is fully playable without one, and **without an account the app never contacts the cloud save server.** Cloud save can be switched off in a build (the Google Play build has it off for now); then none of this section applies.

### 3.1 How your farm is protected (end-to-end encryption)
- When you create an account, your phone makes a random **data key**. Your farm is compressed and **encrypted on your phone** with that key (AES-256-CBC with HMAC-SHA256) before it is uploaded. The server only ever receives the locked copy.
- The data key is itself locked with a key made from your **password** (PBKDF2-HMAC-SHA256, at least 150,000 rounds) and, separately, with your **recovery code**. Your password and recovery code never leave your phone; the server receives only values derived from them.
- If you forget your password **and** lose your recovery code, nobody can unlock your cloud farm, not even us. Your farm on your phone is not affected.

**Limits, stated plainly:**

- Nobody else can read your farm, not even us, **as long as your password is strong and only you know it.** Whoever runs the server holds the database and the server key, so they could try to guess a **weak** password offline. That is why the app refuses passwords shorter than 12 characters, common passwords and passwords that contain your email. A random password of 12 or more characters, or four random words, is not practical to guess.
- Whoever runs the server can test whether a particular email address has an account (they hold the key used to hash emails). They cannot list the emails.
- Whoever runs the server could delete, withhold or roll back your cloud copy, but could not change it or move it to another account without the app noticing.
- Whoever holds the app's signing key could, in theory, ship an app version that leaks passwords. This is true of every end-to-end encrypted app.
- On a rooted phone, other software may be able to read secrets.json.

### 3.2 What the server stores
- **Account id:** A random id your phone made. Why: to keep your data apart from everyone else's.
- **Email:** Only a **keyed hash** (HMAC-SHA256 with a server key). The email itself is never stored. Why: to find your account when you sign in.
- **Sign-in check values:** A keyed hash of a value derived from your password; the PBKDF2 salt and round count. Why: to check your password without knowing it.
- **Locked key bundles:** Your data key, encrypted under your password key (and again with a server key) and under your recovery-code key; a hash of a value derived from your recovery code. Why: so you can unlock your farm on a new phone, or recover with your code.
- **Your farm:** The **encrypted** farm (about 3 KB), its SHA-256 and a revision number; plus **up to three older encrypted copies** from earlier days. Why: cloud save and "Restore an older cloud copy".
- **Dates:** The day the account was made, the last day and month it synced, the day each copy was saved. **Dates only, no times**. Why: sync, older copies, and counting active accounts.
- **Sessions (at most 10 per account):** Hashes of your sign-in tokens and their **exact expiry times**: 1 hour for the short token, 180 days (renewed each time you sync) for the long one, and a 2-minute window after each renewal. Why: to keep you signed in, and to end sessions. This reveals the time your sign-in was last renewed.
- **Failed sign-in counter:** For an existing account only: the number of recent failures, the **exact time** of the first one, and a lock time. Deleted on the next successful sign-in, or after one day. Why: to stop password guessing.
- **Totals:** How many accounts synced each day and each month, and how many were created each day: **counts only**, not linked to any account. Why: to know how many people play (reachability only).

**Not stored:** your email in clear, your password, your recovery code, your farm in readable form, your IP address, device or advertising IDs, your user agent, play time or any in-game events. The server logs only error codes, never request contents, emails, tokens or IP addresses. "Active" means your phone checked or uploaded your cloud copy that day.

### 3.3 When the app goes online with an account
Only while you are signed in: a check about 3 seconds after the game starts and when you come back after 30 minutes or more; an upload at most every 15 minutes while you play (and when you leave the game) if you changed something; and when you tap an account button. Each request carries a generic HarvestHaven/<version> app name.

### 3.4 Who processes the data (processors)
We use established hosting providers, each under its own data processing terms:
- **A server hosting provider** runs the cloud save server. Like any website, it processes your **IP address** and connection details to deliver each request and to apply per-network rate limits. We do not receive or store your IP address.
- **A database hosting provider** stores the database described in 3.2.
- **Our code-hosting provider** stores the short-lived database backups (section 3.6) in the project's private storage.
- **International transfers:** these providers may process data outside your country, including in the United States. Transfers from the EU/UK rely on the providers' Standard Contractual Clauses and, where they are certified, the EU-US Data Privacy Framework.
We do not sell or share account data with anyone else, and we do not use it for advertising.

### 3.5 Lawful basis (GDPR / UK GDPR)
- **Contract** (Art. 6(1)(b)): the account and cloud save are a service you ask for, and we need the data in 3.2 to provide it.
- **Legitimate interest** (Art. 6(1)(f)): the anonymous daily and monthly totals, to know how many people play, and the failed sign-in counter, to protect accounts. Neither is used to profile you.

### 3.6 How long we keep it
- **Until you delete your account.** Inactive accounts are kept until you delete them, so your farm is still there after a long break.
- Deleting removes your account, sessions, cloud copies, older copies and failed sign-in counter at once. Copies may remain for a short time afterwards in the database host's point-in-time restore history (at most **6 hours**) and in the database backups with our code-hosting provider (at most **7 days**).
- The anonymous totals (counts per day and month) are kept; they don't identify you, and deleting an account does not lower past counts.

### 3.7 Your controls
All in the app, under ⚙️ → Save, backup and cloud save → 🔒 Account and cloud save:
- **Export account data:** a file with your account facts (id, created day, last active day, password settings), your encrypted cloud copies and your number of sessions. Your readable farm is already exportable as a backup file.
- **Delete account:** with your password or your recovery code. Everything on the server is removed at once (see 3.6); the farm on your phone stays.
- **Change password, new recovery code, sign out.**
- If you've lost both your password and your recovery code, contact us (section 10). We can't link the data to you (it's encrypted and the email is only a hash), so we will remove an account at your request without proof, if you tell us its email.

### 3.8 Data controller
The controller for account data is the developer of Sunday Acre, an individual (not a company). Contact: privacy.eating191@simplelogin.com.

## 4. Save codes and backup files you choose to share
⚙️ Settings → Save and backup → Export creates a text "save code" containing your game progress and nothing else. It is created only when you ask for it, and it is shared only if you copy or share it yourself. Anyone you give a save code to can load your farm. **Backup files** (.hhsave) work the same way: they hold the same game progress, are written only when you tap Back up, to the one place you pick in Android's file picker (the app is given access to that file only and needs no permission), and go wherever you put them, never to us. Save codes and backup files are **not** encrypted; cloud save is.

## 5. Backups made by Android
If you have turned on Android's device backup (for example Google One / Google Drive backup), Android may include the app's private data in **your** backup, including cloud.json (with your email). The recovery code is not in it: the app never keeps it in its own storage. That backup is controlled by you and Google under your Google account's terms. We never receive it. secrets.json lives in the cache and is not backed up, so after a restore you sign in again.

## 6. Children
- The game itself is suitable for all ages and collects no personal information from anyone who plays without an account.
- **Accounts are for players 16 and older.** Before the first sign-in or sign-up on a phone, the app asks for the month and year of birth. Unless the player has surely turned 16 (the month after the 16th birthday month, since the day isn't asked), the account forms stay hidden and the app says "Ask a parent to set up cloud save for you." The month and year are **not stored**: only "passed" is kept, on the phone.
- We do not knowingly hold account data of anyone under 16 (or under 13 for COPPA). If you believe a child has created an account, contact us (section 10) or delete it in the app; we will remove it.
- Uninstalling the app removes all its data from the device; a cloud account must be deleted in the app first if you want it gone too.

## 7. Your rights (GDPR / UK GDPR, CCPA/CPRA and similar laws)
**Without an account** we hold no personal data, so requests for access, correction, deletion or portability have no data at our end to act on. You stay in full control of the data on your device:
- **Delete:** ⚙️ Settings → *Start a new farm*, or uninstall the app.
- **Portability:** ⚙️ Settings → *Save and backup* gives you your full game data as a backup file or a save code.

**With an account** you can access (Export), delete (Delete account) and change (password, recovery code) your data in the app, as in 3.7. You may also object to the anonymous counts, restrict processing, or complain to your data protection authority. Because the email is stored only as a hash, we can't correct it: an email typed wrongly at sign-up can't be changed, but you can delete the account and create a new one.

We do not sell or share personal information as defined by the CCPA/CPRA.

## 8. Third-party components
The app is built with the Godot Engine and bundles Noto Emoji images, the Nunito font and a list of common passwords (SecLists, used only on the phone to refuse weak passwords). None of these collect data. Their licences are listed in the app (⚙️ → Licenses). The service providers for cloud save are described in 3.4.

## 9. Changes to this policy
If a future version changes anything above, we will update this policy **before** that version is released and change the "Last updated" date. Material changes will be mentioned in the release notes. We can't email you about changes, because we don't store your email address.

## 10. Contact
Questions about this policy, or requests about an account: privacy.eating191@simplelogin.com.
