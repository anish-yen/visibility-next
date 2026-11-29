import { redirect } from "next/navigation";
import { ManualImportForm } from "@/components/dashboard/ManualImportForm";
import { SignedInHome } from "@/components/dashboard/SignedInHome";
import { createClient } from "@/lib/supabase/server";

/** Private, unlinked page. The backend only accepts submissions from
 *  MANUAL_IMPORT_EMAILS, so anyone else who finds it gets an error. */
export default async function ManualImportPage() {
  const supabase = createClient();
  const {
    data: { user },
  } = await supabase.auth.getUser();

  if (!user?.email) {
    redirect("/login?next=/manual");
  }

  return (
    <SignedInHome email={user.email}>
      <ManualImportForm />
    </SignedInHome>
  );
}
