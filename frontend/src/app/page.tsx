import { redirect } from 'next/navigation';

/**
 * Root route — bounce to the compose page (default landing per
 * CLAUDE.md §18.1). The protected (app)/layout will redirect to /login if
 * the user is not authenticated.
 */
export default function RootPage(): never {
  redirect('/compose');
}
