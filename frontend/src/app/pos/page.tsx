"use client";

import { OpenRegister } from "@/components/pos/register-dialogs";
import { Till } from "@/components/pos/till";
import { ErrorNotice, Loading } from "@/components/ui";
import { canAnywhere } from "@/lib/permissions";
import { useCurrentSession } from "@/lib/pos";
import { useMe } from "@/lib/session";

export default function PosPage() {
  const { data: me } = useMe();
  const allowed = canAnywhere(me, "sales.create") && canAnywhere(me, "pos.open_register");
  const session = useCurrentSession();
  if (!allowed) return <p className="py-6 text-sm">Your account cannot sell at a till. Ask a manager for the Cashier role in your branch.</p>;
  if (session.isPending) return <Loading />;
  if (session.error) return <ErrorNotice error={session.error} />;
  return session.data ? <Till key={session.data.id} session={session.data} /> : <OpenRegister />;
}
