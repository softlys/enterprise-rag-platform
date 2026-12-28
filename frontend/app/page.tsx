import { cookies } from "next/headers";
import { Session } from "../components/workspace";
export default async function Page() {
  return <Session hasCookie={(await cookies()).has("folio_session")} />;
}
