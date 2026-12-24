import { expect, test } from '@playwright/test';

test('shows the development shell', async ({ page }) => {
  await page.goto('/');

  await expect(page.getByRole('heading', { name: 'DASSO' })).toBeVisible();
  await expect(
    page.getByText('Application en cours de développement.'),
  ).toBeVisible();
});
