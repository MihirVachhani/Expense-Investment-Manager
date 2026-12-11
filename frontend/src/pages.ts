export const pages = [
  {
    id: 'overview',
    title: 'Overview Dashboard',
    phase: 6,
    subtitle: 'Your financial position',
    description: 'See owned assets, recorded liabilities and reconciled net worth at book cost.',
  },
  {
    id: 'personal',
    title: 'Personal Expense',
    phase: 2,
    subtitle: 'Income and everyday spending',
    description:
      'Record daily income and expenses, review linked entries, and see your personal dashboard.',
  },
  {
    id: 'accounts',
    title: 'Bank Accounts & Cash',
    phase: 2,
    subtitle: 'Cash and accounts',
    description: 'Manage three banks, one shared cash wallet, linked transfers and balance corrections.',
  },
  {
    id: 'investments',
    title: 'Demat & Investments',
    phase: 3,
    subtitle: 'Investment dashboard',
    description:
      'Manage two brokers, actual stock/ETF fills, settlements, cost basis and realized investment returns.',
  },
  {
    id: 'ipo',
    title: 'IPO Manager',
    phase: 5,
    subtitle: 'IPO dashboard',
    description:
      'Track applications, actual allotments and sales, original advances and linked friend settlements.',
  },
  {
    id: 'deposits',
    title: 'Fixed Deposits',
    phase: 4,
    subtitle: 'Term deposits',
    description: 'Manage deposit contracts, linked bank cash, interest and actual maturity receipts.',
  },
  {
    id: 'reports',
    title: 'Reports & Analytics',
    phase: 6,
    subtitle: 'Reports and reconciliation',
    description: 'Filter ledger activity, compare dated balances and inspect the underlying postings.',
  },
  {
    id: 'settings',
    title: 'Settings & Backup',
    phase: 1,
    subtitle: 'Workspace preferences',
    description: 'Manage the display and accounting preferences for this installation.',
  },
] as const;

export type Page = (typeof pages)[number];
export function currentPage(): Page {
  return pages.find((p) => `/app/${p.id}` === location.pathname) ?? pages[0];
}

export function resumeWorkspace(firstRun = false) {
  const requested = new URLSearchParams(location.search).get('next');
  const target =
    pages.find((p) => p.id === requested)?.id ??
    (firstRun && location.pathname === '/' ? 'accounts' : currentPage().id);
  history.replaceState(null, '', `/app/${target}`);
}
