// Posts one finished video through the website's own upload page. post.py adds the last lines and runs it
// with playwright-cli. Every function returns the link or a short confirmation, or throws before posting.
const words = async l => (await l.innerText()).replace(/\s+/g, ' ');
const clickIfThere = async (l, ms = 2500) => { try { await l.click({timeout: ms}); } catch { /* not shown this time */ } };
const type = async (p, box, text) => {
  await box.click({timeout: 5000}).catch(() => box.focus()); // the hashtag list can cover the box
  await p.keyboard.press('Control+A');
  await p.keyboard.insertText(text);
  const got = (await box.innerText()).replace(/\s+/g, ' ').trim();
  if (got !== text) throw new Error(`text did not go in: "${got}"`);
};

async function youtube(p, v) {
  await p.goto(`https://studio.youtube.com/channel/${v.account}/videos/upload?d=ud`, {waitUntil: 'domcontentloaded'});
  const d = p.locator('ytcp-uploads-dialog');
  const file = d.locator('input[type=file]').first();
  await file.waitFor({state: 'attached', timeout: 40000});
  if (!p.url().includes(v.account)) throw new Error('wrong YouTube channel');
  await file.setInputFiles(v.file);
  await d.locator('#textbox').nth(1).waitFor({timeout: 60000});
  await p.waitForTimeout(3000); // the page writes the file name into the title late
  if (/upload limit reached/i.test(await words(d))) throw new Error('YouTube daily upload limit reached');
  await type(p, d.locator('#textbox').nth(0), v.title);
  await type(p, d.locator('#textbox').nth(1), v.caption);
  await d.locator('tp-yt-paper-radio-button[name=VIDEO_MADE_FOR_KIDS_NOT_MFK]').click();
  await d.getByText(/youtube\.com\/shorts\/|youtu\.be\//).first().waitFor({timeout: 90000}); // the link shows late
  const link = (await words(d)).match(/https:\/\/(youtube\.com\/shorts|youtu\.be)\/[\w-]+/)[0];
  for (let i = 0; i < 3; i++) { await d.locator('#next-button').click(); await p.waitForTimeout(1200); }
  await d.getByText(/Checks complete/).first().waitFor({timeout: 420000});
  if (!/No issues found/.test(await words(d))) throw new Error('YouTube found an issue, look at the draft ' + link);
  await d.locator('tp-yt-paper-radio-button[name=PUBLIC]').click();
  await d.locator('#done-button').click();
  await p.getByText(/Video published/).first().waitFor({timeout: 60000});
  return link;
}

async function tiktok(p, v) {
  await p.goto('https://www.tiktok.com/tiktokstudio', {waitUntil: 'domcontentloaded'});
  await p.getByText(v.account, {exact: true}).first().waitFor({timeout: 30000}); // right account
  await p.goto('https://www.tiktok.com/tiktokstudio/upload', {waitUntil: 'domcontentloaded'});
  const file = p.locator('input[type=file]').first();
  await file.waitFor({state: 'attached', timeout: 40000});
  await file.setInputFiles(v.file);
  await p.getByText(/^Uploaded/).first().waitFor({timeout: 180000});
  await clickIfThere(p.getByRole('button', {name: 'Cancel', exact: true}), 5000); // offer to change account settings
  await clickIfThere(p.getByRole('button', {name: 'Got it', exact: true}));
  await type(p, p.locator('[contenteditable=true]').first(), `${v.title.replace(' #shorts', '')} ${v.caption}`);
  await p.locator('[data-e2e=post_video_button]').click();
  await clickIfThere(p.getByRole('button', {name: /^Post now$/}), 5000);
  await p.waitForURL(/tiktokstudio\/content/, {timeout: 90000});
  return 'posted';
}

async function instagram(p, v) {
  await p.goto('https://www.instagram.com/accounts/edit/', {waitUntil: 'domcontentloaded'});
  await p.locator('main').getByText(v.account, {exact: true}).first().waitFor({timeout: 30000}); // right account
  await p.goto('https://www.instagram.com/', {waitUntil: 'domcontentloaded'});
  await p.locator('a[role=link]:has(svg[aria-label="Post"]), [role=button]:has(svg[aria-label="Post"]), a:has(svg[aria-label="New post"])').first().click({timeout: 30000});
  await p.locator('[role=dialog] input[type=file]').first().setInputFiles(v.file);
  await clickIfThere(p.getByRole('button', {name: 'OK', exact: true}), 10000); // "video posts are now reels"
  const d = p.locator('[role=dialog]').filter({hasText: 'Next'}).last();
  await d.locator('button:has(svg[aria-label="Select crop"])').click({timeout: 30000});
  await p.getByText('9:16', {exact: true}).click();
  const next = p.locator('[role=dialog]').getByRole('button', {name: 'Next', exact: true});
  await next.click();
  await p.waitForTimeout(2500);
  await next.click();
  const box = p.locator('[role=dialog] [contenteditable=true]').first();
  await box.waitFor({timeout: 30000});
  await type(p, box, `${v.title.replace(' #shorts', '')} ${v.caption}`);
  await p.locator('[role=dialog]').getByRole('button', {name: 'Share', exact: true}).click();
  await p.getByText(/has been shared/).first().waitFor({timeout: 420000});
  return 'posted';
}

// Followers and views on every platform, for stats.csv, and views of each video, for views.json. A number that cannot be found is left empty.
async function track(p, a) {
  const read = async (url, ready) => {
    await p.goto(url, {waitUntil: 'domcontentloaded'});
    await p.getByText(ready).first().waitFor({timeout: 30000}).catch(() => 0);
    await p.waitForTimeout(3000);
    return (await p.evaluate(() => document.body.innerText)).replace(/\s+/g, ' ');
  };
  const pick = (t, re) => (t.match(re) || ['', ''])[1];
  const n = '([\\d.,]+[KMB]?)';
  const yt = await read(`https://studio.youtube.com/channel/${a.youtube}`, 'Current subscribers');
  const tt = await read('https://www.tiktok.com/tiktokstudio', 'Video views');
  const ig = await read(`https://www.instagram.com/${a.instagram}/reels/`, 'followers');
  const igViews = await p.locator('a[href*="/reel/"]').allInnerTexts();
  await p.goto(`https://studio.youtube.com/channel/${a.youtube}/videos/short`, {waitUntil: 'domcontentloaded'});
  await p.locator('ytcp-video-row').first().waitFor({timeout: 30000}).catch(() => 0);
  const ytRows = await p.locator('ytcp-video-row').evaluateAll(e => e.map(x => [x.querySelector('#video-title')?.innerText.trim(), x.querySelector('.tablecell-views')?.innerText.trim()]));
  const posts = await read('https://www.tiktok.com/tiktokstudio/content', 'Privacy');
  const videos = {youtube: ytRows, tiktok: a.titles.map(t => [t, pick(posts.slice(posts.indexOf(t)), RegExp('[AP]M (?:Everyone|Friends|Only you) ' + n))]),
    instagram: igViews.map(t => t.trim().split(/\s+/).pop())};
  return {videos, yt_subs: pick(yt, RegExp('Current subscribers ' + n)), yt_views_28d: pick(yt, RegExp('Last 28 days Views ' + n)),
    tt_followers: pick(tt, RegExp('Followers ' + n)), tt_views_7d: pick(tt, RegExp('Video views ' + n)),
    ig_posts: pick(ig, RegExp(n + ' posts?')), ig_followers: pick(ig, RegExp(n + ' followers?')),
    ig_views_each: igViews.map(t => t.trim().split(/\s+/).pop()).join(' ')};
}
