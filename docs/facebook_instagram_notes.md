# Facebook and Instagram setup notes

Meta/Facebook/Instagram access is not the same as reading normal webpages.

## Safe options

1. Add public pages to `config/sources.yml` as `facebook_public`.
   - This is best-effort only.
   - It may fail if Meta blocks anonymous page access.

2. Use official Meta Graph API for pages you own/manage.
   - Requires a Meta developer app.
   - Requires permissions such as page read/content permissions.
   - This is the cleanest long-term approach.

3. Use manual source intake.
   - Have staff paste interesting Facebook links into a Google Sheet.
   - The scanner can later be extended to read that published CSV.

## Avoid

- scraping private groups
- bypassing login walls
- copying posts without permission
- using personal account cookies in automation

## Practical recommendation for Overtime

Start with official websites and public pages. For Facebook, maintain a watchlist of pages such as:

- Battle Mountain Chamber
- Lander County pages
- local school/activity pages
- Battle Mountain Raceway
- local buy/sell/community pages only if public and allowed

Then review the daily email and manually approve final Facebook/Instagram posts.
