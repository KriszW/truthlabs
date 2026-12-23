# Publish the extension

Pushing a tag such as `extension-v0.1.1` uploads the extension to the Chrome Web Store and submits it
for review. Once Google approves it, it goes live on its own.

You set this up once. No password or key is stored on GitHub: Google trusts this repository's
publishing job directly.

- [Set up](#set-up)
- [Release a new version](#release-a-new-version)
- [If it fails](#if-it-fails)

## Set up

### 1. Upload the first version by hand

Google's API can only update an extension that already exists.

1. Register in the [Developer Dashboard](https://chrome.google.com/webstore/devconsole). Google charges
   a one-time fee.
2. Open the latest [CI run](https://github.com/KriszW/truthlabs/actions/workflows/ci.yml) and download
   `truthlabs-extension` under **Artifacts**.
3. In the dashboard, add a new item and upload that ZIP.
4. Fill in the store listing and the privacy tab, then submit it for review.

The dashboard asks why the extension needs each permission:

| Permission | Why |
|---|---|
| `contextMenus` | Adds **Fact-check** to the right-click menu for selected text |
| `sidePanel` | Shows the extension next to the page |
| `storage` | Remembers the sign-in, the server address and the last check |
| `localhost` and `127.0.0.1` | Connects to a TruthLabs server on the same computer |
| Other `https` sites (optional) | Connects to the server the user enters. Chrome asks for that one site only. |

Listening to a tab needs no permission, because Chrome asks the user to pick the tab each time. Describe
the feature prominently in the store listing all the same, and mention it on the privacy tab: the sound of
the picked tab goes to the user's server, to be turned into text.

You also need:

- **A privacy policy at a public address.** Read [PRIVACY.md](../PRIVACY.md) and make sure you can keep
  its promises. Then enter `https://github.com/KriszW/truthlabs/blob/main/PRIVACY.md`, which works once
  the file is on `main`. The policy sends questions to the contact address on your store page, so add one
  that you read.
- **A server Google's reviewers can use.** Without one they only see a sign-in screen. Put its address
  and a test account under **Test instructions**.

### 2. Let GitHub sign in to Google

You need a [Google Cloud](https://console.cloud.google.com/) project. Open Cloud Shell there and run
these commands, with your own project ID in the first one.

```bash
export PROJECT_ID=your-project-id
```

```bash
gcloud services enable chromewebstore.googleapis.com iam.googleapis.com iamcredentials.googleapis.com sts.googleapis.com --project="$PROJECT_ID"
```

Create the account that publishes:

```bash
gcloud iam service-accounts create extension-publisher --project="$PROJECT_ID"
```

Trust the `chrome-web-store` environment of this repository, and nothing else. `1506458879` is the ID
of `KriszW/truthlabs`. In a fork, use the `id` from `https://api.github.com/repos/OWNER/REPO`.

```bash
gcloud iam workload-identity-pools create github --project="$PROJECT_ID" --location=global
```

```bash
gcloud iam workload-identity-pools providers create-oidc truthlabs \
  --project="$PROJECT_ID" --location=global --workload-identity-pool=github \
  --issuer-uri="https://token.actions.githubusercontent.com" \
  --attribute-mapping="google.subject=assertion.sub,attribute.repository_id=assertion.repository_id" \
  --attribute-condition="assertion.repository_id == '1506458879' && assertion.environment == 'chrome-web-store'"
```

```bash
gcloud iam service-accounts add-iam-policy-binding "extension-publisher@$PROJECT_ID.iam.gserviceaccount.com" \
  --project="$PROJECT_ID" --role=roles/iam.workloadIdentityUser \
  --member="principalSet://iam.googleapis.com/$(gcloud iam workload-identity-pools describe github --project="$PROJECT_ID" --location=global --format='value(name)')/attribute.repository_id/1506458879"
```

Print the two values you need in step 4:

```bash
gcloud iam workload-identity-pools providers describe truthlabs --project="$PROJECT_ID" --location=global --workload-identity-pool=github --format='value(name)'
```

```bash
echo "extension-publisher@$PROJECT_ID.iam.gserviceaccount.com"
```

### 3. Give that account access to the store

In the Developer Dashboard, open **Account** and add the service account's email address. Google allows
one per publisher.

### 4. Tell GitHub where to publish

In the repository, open **Settings > Environments** and create `chrome-web-store`. Then:

- **Limit it to release tags.** Under **Deployment branches and tags**, add the tag rule
  `extension-v*`.
- **Ask for approval, if you like.** With **Required reviewers**, every release waits until someone
  approves it.
- **Add these environment variables.** None of them is secret.

| Variable | Value |
|---|---|
| `CHROME_PUBLISHER_ID` | Your publisher ID, from the Developer Dashboard's account or settings page |
| `CHROME_EXTENSION_ID` | The 32-letter ID of the extension, from its page in the dashboard |
| `GOOGLE_IDENTITY_PROVIDER` | The first value from step 2. It starts with `projects/`. |
| `GOOGLE_SERVICE_ACCOUNT` | The second value from step 2, an email address |

## Release a new version

1. Raise `version` in `extension/manifest.json` and merge that to `main`.
2. Tag it with the same number, and push the tag:

```bash
git checkout main && git pull
```

```bash
git tag extension-v0.1.1 && git push origin extension-v0.1.1
```

Follow it under **Actions > Publish extension**. The job ends when the extension is submitted. Google
emails you about the review.

## If it fails

| Message | What to do |
|---|---|
| **... is not set** | Add that variable to the `chrome-web-store` environment. |
| **The tag is ..., but the manifest says ...** | The tag and `version` must match. Delete the tag, fix the version and tag again. |
| The Google sign-in step fails | Compare the variables with step 2. New Google settings can take five minutes to work. |
| **The Chrome Web Store refused the request** | The reason follows the message. Often the version is not higher than the last one, or the listing is incomplete. |

After fixing a setting, choose **Re-run jobs** on the failed run. You don't need a new tag.
