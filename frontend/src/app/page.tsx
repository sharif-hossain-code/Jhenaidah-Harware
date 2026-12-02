import { redirect } from "next/navigation";

/** The site opens on the English storefront; staff sign in from the store footer or /login. */
export default function Home() {
  redirect("/en");
}
