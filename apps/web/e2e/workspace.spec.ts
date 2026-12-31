import { expect, test, type Page } from "@playwright/test";

import { Mailbox } from "./mailbox";

const PASSWORD = "correct horse battery";
const mailbox = new Mailbox();
const problems: string[] = [];

test.beforeAll(() => mailbox.open());
test.afterAll(() => mailbox.close());

test.beforeEach(({ page }) => {
  problems.length = 0;
  watch(page);
});
test.afterEach(() => expect(problems).toEqual([]));

/** Fails the test on script errors, including anything the content security policy blocks. */
function watch(page: Page) {
  page.on("pageerror", (error) => problems.push(error.message));
  page.on("console", (message) => {
    if (message.type() === "error" && !message.text().startsWith("Failed to load resource")) {
      problems.push(message.text());
    }
  });
}

async function register(page: Page, name: string, workspace: string) {
  const email = `${name.toLowerCase()}-${Date.now()}@example.com`;
  await page.goto("/register");
  await page.getByLabel("Your name").fill(name);
  await page.getByLabel("Work email").fill(email);
  await page.getByLabel("Workspace name").fill(workspace);
  await page.getByLabel("Password").fill(PASSWORD);
  await page.getByRole("button", { name: "Create account" }).click();
  await expect(page.getByRole("heading", { level: 1, name: workspace, exact: true })).toBeVisible();
  return email;
}

async function verify(page: Page, email: string) {
  await page.goto(await mailbox.link(email));
  await page.getByRole("button", { name: "Verify email address" }).click();
  await page.getByRole("link", { name: "Open dashboard" }).click();
}

test("set up a workspace and bring in a teammate", async ({ page, browser }) => {
  const ana = await register(page, "Ana", "Ana Studio");
  await expect(page.getByText("5 of 5 steps left")).toBeVisible();
  await page.getByRole("link", { name: "Team" }).click();
  await expect(page.getByRole("button", { name: "Invite" })).toBeDisabled();
  await verify(page, ana);
  await expect(page.getByText("4 of 5 steps left")).toBeVisible();

  await page.getByRole("link", { name: "Add details" }).click();
  await page.getByLabel("Country").selectOption("AU");
  await page.getByLabel("Postal address").fill("1 Example St, Melbourne VIC 3000");
  await page.getByRole("button", { name: "Save changes" }).click();
  await expect(page.getByText("Changes saved.")).toBeVisible();
  await page.reload();
  await expect(page.getByLabel("Country")).toHaveValue("AU");

  const cal = `cal-${Date.now()}@example.com`;
  await page.getByRole("link", { name: "Team" }).click();
  await page.getByRole("button", { name: "Invite" }).click();
  await page.getByRole("dialog").getByLabel("Email").fill(cal);
  await page.getByRole("dialog").getByLabel("Role").selectOption("viewer");
  await page.getByRole("button", { name: "Send invitation" }).click();
  await expect(page.getByText(`Invitation on its way to ${cal}.`)).toBeVisible();

  const guest = await (await browser.newContext()).newPage();
  watch(guest);
  await guest.goto(await mailbox.link(cal));
  await expect(guest.getByRole("heading", { name: "Join Ana Studio" })).toBeVisible();
  await guest.getByLabel("Your name").fill("Cal");
  await guest.getByLabel("Password").fill(PASSWORD);
  await guest.getByRole("button", { name: "Create account and join" }).click();
  await expect(guest.getByRole("heading", { level: 1, name: "Ana Studio", exact: true })).toBeVisible();
  // A viewer sees no controls they cannot use, and pages explain why they are closed.
  await expect(guest.getByRole("link", { name: "Activity log" })).toHaveCount(0);
  await guest.goto("/activity");
  await expect(guest.getByText("You do not have access to this page")).toBeVisible();
  await guest.goto("/settings");
  await expect(guest.getByLabel("Workspace name")).toBeDisabled();

  await page.goto("/dashboard");
  await expect(page.getByText("2 of 5 steps left")).toBeVisible();
  await expect(page.getByText(`${cal} joined as viewer`)).toBeVisible();

  await page.getByRole("link", { name: "Team" }).click();
  await page.getByLabel("Role of Cal").selectOption("manager");
  await expect(page.getByLabel("Role of Cal")).toHaveValue("manager");
  await page.getByRole("listitem").filter({ hasText: cal }).getByRole("button", { name: "Remove" }).click();
  await page.getByRole("dialog").getByRole("button", { name: "Remove" }).click();
  await expect(page.getByLabel("Role of Cal")).toHaveCount(0);
  await guest.goto("/dashboard");
  await expect(guest.getByRole("heading", { name: "Create a workspace" })).toBeVisible();
});

test("an existing user joins a second workspace and switches between them", async ({ page, browser }) => {
  const bob = await register(page, "Bob", "Bob Ltd");
  await verify(page, bob);
  const other = await (await browser.newContext()).newPage();
  const dee = await register(other, "Dee", "Dee Ltd");
  await verify(other, dee);
  await other.getByRole("link", { name: "Team" }).click();
  await other.getByRole("button", { name: "Invite" }).click();
  await other.getByRole("dialog").getByLabel("Email").fill(bob);
  await other.getByRole("button", { name: "Send invitation" }).click();

  const invitation = await mailbox.link(bob);
  await page.getByRole("button", { name: "Sign out" }).click();
  await expect(page).toHaveURL(/\/login/);
  await page.goto(invitation);
  await page.getByRole("link", { name: `Sign in as ${bob}` }).click();
  await page.getByLabel("Email").fill(bob);
  await page.getByLabel("Password").fill(PASSWORD);
  await page.getByRole("button", { name: "Sign in" }).click();
  await page.getByRole("button", { name: "Accept invitation" }).click();
  await expect(page.getByRole("heading", { level: 1, name: "Dee Ltd", exact: true })).toBeVisible();
  await page.getByLabel("Workspace").selectOption({ label: "Bob Ltd" });
  await expect(page.getByRole("heading", { level: 1, name: "Bob Ltd", exact: true })).toBeVisible();
});

test("reset a forgotten password", async ({ page }) => {
  const eve = await register(page, "Eve", "Eve Ltd");
  await mailbox.link(eve);
  await page.getByRole("button", { name: "Sign out" }).click();
  await page.getByRole("link", { name: "Forgot your password?" }).click();
  // The sign-in page has an Email field too, so wait for the right page.
  await expect(page.getByRole("heading", { name: "Reset your password" })).toBeVisible();
  await page.getByLabel("Email").fill(eve);
  await page.getByRole("button", { name: "Send reset link" }).click();
  await expect(page.getByText("a reset link is on its way")).toBeVisible();
  await page.goto(await mailbox.link(eve));
  await page.getByLabel("New password").fill("a different passphrase");
  await page.getByRole("button", { name: "Change password" }).click();
  await page.getByRole("link", { name: "Sign in" }).click();
  await expect(page.getByRole("heading", { name: "Sign in" })).toBeVisible();
  await page.getByLabel("Email").fill(eve);
  await page.getByLabel("Password").fill(PASSWORD);
  await page.getByRole("button", { name: "Sign in" }).click();
  await expect(page.getByText("Email or password is incorrect.")).toBeVisible();
  await page.getByLabel("Password").fill("a different passphrase");
  await page.getByRole("button", { name: "Sign in" }).click();
  await expect(page.getByRole("heading", { level: 1, name: "Eve Ltd", exact: true })).toBeVisible();
});

test("describe a service, import a list and find businesses", async ({ page }) => {
  await register(page, "Gus", "Gus Agency");
  await page.getByRole("link", { name: "Add a service" }).click();
  await page.getByRole("button", { name: "Add service" }).click();
  const dialog = page.getByRole("dialog");
  await dialog.getByLabel("Name").fill("Web design");
  await dialog.getByLabel("What you do").fill("Fast websites for clinics");
  await dialog.getByLabel("Problems it fixes").fill("Site is slow on phones\nNo online booking");
  await dialog.getByRole("button", { name: "Add service" }).click();
  await expect(page.getByText("Fixes: Site is slow on phones; No online booking")).toBeVisible();

  await page.getByRole("link", { name: "Leads", exact: true }).click();
  await page.getByRole("link", { name: "Import CSV" }).first().click();
  // "Café" in the encoding Windows spreadsheets use.
  const csv = Buffer.from(
    "Company;Web;Town;Email\r\nCaf\xe9 Luna;luna.example;Sydney;a@luna.example\r\n;x.example;;\r\nBright;p1.example;Sydney;\r\n",
    "latin1",
  );
  await page.getByLabel("CSV file").setInputFiles({ name: "list.csv", mimeType: "text/csv", buffer: csv });
  await expect(page.getByRole("cell", { name: "Café Luna" })).toBeVisible();
  await expect(page.getByText("Not imported: Email.")).toBeVisible();
  await page.getByRole("button", { name: "Import 3 rows" }).click();
  const imported = page.getByRole("listitem").filter({ hasText: "Import list.csv" });
  await expect(imported.getByText("Finished")).toBeVisible();
  await expect(imported.getByText("2 added, 1 without a name")).toBeVisible();
  await imported.getByText("1 row needs a look").click();
  await expect(imported.getByText("Row 3:")).toBeVisible();

  await page.getByRole("link", { name: "Find businesses" }).click();
  await page.getByLabel("Type of business").fill("dentist");
  await page.getByRole("button", { name: "Search" }).click();
  await expect(page.getByText("Enter a city or a state.")).toBeVisible();
  await page.getByLabel("City or suburb").fill("Sydney");
  await page.getByRole("button", { name: "Search" }).click();
  await expect(page.getByRole("heading", { name: "2 businesses found" })).toBeVisible();
  await expect(page.getByText("In your leads")).toHaveCount(1);
  await page.getByRole("button", { name: "Add to leads" }).click();
  await expect(page.getByText("1 added, 1 already in your leads")).toBeVisible();

  await page.getByRole("link", { name: "All leads" }).click();
  await page.getByLabel("Search leads").fill("dental");
  await expect(page.getByRole("link", { name: "Café Luna" })).toHaveCount(0);
  await page.getByRole("link", { name: "Old Dental" }).click();
  await expect(page.getByText("Listing last confirmed over three years ago")).toBeVisible();
  await page.getByLabel("Category").fill("Family dentist");
  await page.getByText("Qualified", { exact: true }).click();
  await expect(page.getByRole("radio", { name: "Qualified" })).toBeChecked();
  // Deciding must not throw away details still being edited.
  await expect(page.getByLabel("Category")).toHaveValue("Family dentist");
  await page.getByRole("button", { name: "Save changes" }).click();
  await expect(page.getByText("Changes saved.")).toBeVisible();
  await page.getByLabel("Notes").fill("Ask about booking");
  await page.getByRole("button", { name: "Save notes" }).click();
  await page.reload();
  await expect(page.getByLabel("Notes")).toHaveValue("Ask about booking");
  await expect(page.getByRole("radio", { name: "Qualified" })).toBeChecked();

  await page.getByRole("link", { name: "All leads" }).click();
  await page.getByLabel("Select Café Luna").check();
  await page.getByRole("button", { name: "Mark as not a fit" }).click();
  await expect(page.getByText("1 selected")).toHaveCount(0);
  await page.getByLabel("Status").selectOption("not_a_fit");
  await expect(page.getByRole("link", { name: "Old Dental" })).toHaveCount(0);
  await page.getByRole("link", { name: "Café Luna" }).click();
  await page.getByRole("button", { name: "Delete lead" }).click();
  await page.getByRole("dialog").getByRole("button", { name: "Delete" }).click();
  await expect(page).toHaveURL(/\/leads$/);
  await expect(page.getByRole("link", { name: "Old Dental" })).toBeVisible();
  await expect(page.getByRole("link", { name: "Café Luna" })).toHaveCount(0);

  await page.getByRole("button", { name: "Add lead" }).click();
  await dialog.getByLabel("Business name").fill("Someone else");
  await dialog.getByLabel("Website").fill("www.p2.example");
  await dialog.getByRole("button", { name: "Add lead" }).click();
  await expect(dialog.getByText("Old Dental is already in your leads.")).toBeVisible();
});

test("research a website and read the evidence", async ({ page }) => {
  test.setTimeout(120_000);
  await register(page, "Hana", "Hana Studio");
  await page.goto("/services");
  await page.getByRole("button", { name: "Add service" }).click();
  const dialog = page.getByRole("dialog");
  await dialog.getByLabel("Name").fill("Website redesign");
  await dialog.getByLabel("What you do").fill("Fast websites for clinics");
  await dialog.getByLabel("Problems it fixes").fill("Site is slow on phones");
  await dialog.getByRole("button", { name: "Add service" }).click();
  await expect(page.getByText("Fixes: Site is slow on phones")).toBeVisible();

  await page.goto("/leads");
  for (const [name, website] of [
    ["Flawed Pty Ltd", "http://flawed.test"],
    ["Blocked Pty Ltd", "http://blocked.test"],
    ["No Website", ""],
  ]) {
    await page.getByRole("button", { name: "Add lead" }).click();
    await dialog.getByLabel("Business name").fill(name!);
    await dialog.getByLabel("Website").fill(website!);
    await dialog.getByRole("button", { name: "Add lead" }).click();
    await expect(page.getByRole("link", { name })).toBeVisible();
  }

  await page.getByRole("link", { name: "No Website" }).click();
  await expect(page.getByText("This lead has no website of its own")).toBeVisible();
  await expect(page.getByRole("button", { name: "Research website" })).toHaveCount(0);

  await page.goto("/leads");
  await page.getByRole("link", { name: "Flawed Pty Ltd" }).click();
  await page.getByRole("button", { name: "Research website" }).click();
  await expect(page.getByRole("heading", { name: /^Problems found/ })).toBeVisible({ timeout: 60_000 });
  await expect(page.getByRole("heading", { name: /links to pages that do not exist/ })).toBeVisible();
  await expect(page.getByText("“Old offer” goes to http://flawed.test/gone")).toBeVisible();
  await expect(page.getByText(/Relevance \d+\/100/)).toBeVisible();
  await expect(page.getByRole("heading", { name: /^Not tested/ })).toBeVisible();
  const picture = page.getByRole("img", { name: "flawed.test on a phone" });
  await picture.scrollIntoViewIfNeeded();
  await expect.poll(() => picture.evaluate((image: HTMLImageElement) => image.naturalWidth)).toBe(390);
  await expect(page.getByRole("button", { name: "Research again" })).toBeEnabled();

  await page.goto("/leads");
  await page.getByLabel("Select Blocked Pty Ltd").check();
  await page.getByRole("button", { name: "Research websites" }).click();
  await expect(page.getByText("0 researched, 1 could not be read")).toBeVisible({ timeout: 30_000 });
  await page.getByRole("link", { name: "All leads" }).click();
  await page.getByRole("link", { name: "Blocked Pty Ltd" }).click();
  await expect(page.getByText("The website turned our visit away (code 403).")).toBeVisible();
  await expect(page.getByText(/Problems found/)).toHaveCount(0);
});

test("private pages ask for sign-in and return to the same page", async ({ page }) => {
  const email = await register(page, "Fay", "Fay Ltd");
  await page.getByRole("button", { name: "Sign out" }).click();
  await expect(page).toHaveURL(/\/login$/);
  await page.goto("/team");
  await expect(page).toHaveURL("/login?next=%2Fteam");
  await page.getByLabel("Email").fill(email);
  await page.getByLabel("Password").fill(PASSWORD);
  await page.getByRole("button", { name: "Sign in" }).click();
  await expect(page.getByRole("heading", { level: 1, name: "Team", exact: true })).toBeVisible();
});

test("forms wait for the page to be ready, so nothing typed is lost", async ({ browser }) => {
  const page = await (await browser.newContext({ javaScriptEnabled: false })).newPage();
  await page.goto("/forgot-password");
  await expect(page.getByRole("button", { name: "Send reset link" })).toBeDisabled();
});

test("pages carry a strict content security policy", async ({ page }) => {
  const response = await page.goto("/");
  const policy = response!.headers()["content-security-policy"];
  expect(policy).toMatch(/script-src 'self' 'nonce-[^']+' 'strict-dynamic'/);
  expect(policy).toContain("frame-ancestors 'none'");
  await expect(page.getByRole("heading", { level: 1 })).toBeVisible();
});
