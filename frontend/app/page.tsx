import { headers } from 'next/headers';
import { UserDashboard } from '@/components/user-portal/UserDashboard';
import { getAppConfig } from '@/lib/utils';

export default async function Page() {
  const hdrs = await headers();
  const appConfig = await getAppConfig(hdrs);

  return <UserDashboard appConfig={appConfig} />;
}
