const TITLES: [RegExp, string][] = [
  [/^\/$/, 'Verify a batch'], [/^\/login/, 'Sign in'], [/^\/dashboard/, 'Dashboard'], [/^\/history/, 'Batch history'],
  [/^\/verify\//, 'Batch verification'], [/^\/v\//, 'Pack verification'], [/^\/auditor\/review/, 'Review queue'],
  [/^\/auditor\/rejected/, 'Rejected attempts'], [/^\/auditor\/duplicates/, 'Duplicate scans'], [/^\/admin/, 'Participants and users'],
]

export const titleFor = (path: string): string => TITLES.find(([re]) => re.test(path))?.[1] ?? 'Page not found'
