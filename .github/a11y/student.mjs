// The scan signs in as a professor (a11ybot), so this flow covers the pages
// only students see, signed in as the student that seed.py creates.
export default async function ({ app, baseUrl, newPage, scan, step }) {
  const page = await newPage({ signedIn: false });
  await step("sign in as the student", async () => {
    await page.goto(`${baseUrl}/accounts/login/`);
    await page.fill('input[name="login"]', "student");
    await page.fill('input[name="password"]', "a11y-demo-student");
    await Promise.all([
      page.waitForURL((url) => !url.pathname.startsWith("/accounts/login/")),
      page.click("form button[type=submit], form input[type=submit]"),
    ]);
  });
  const pages = {
    "home": "/",
    "find a professor": "/professors/",
    "all courses": "/courses/",
    "my reservations": "/my-reservations/",
    "edit profile": app.studentProfile,
    "join a queue": app.joinQueue,
  };
  for (const [name, path] of Object.entries(pages)) {
    await step(`open ${name}`, () => page.goto(`${baseUrl}${path}`));
    await scan(page, name);
  }
}
