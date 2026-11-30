import Link from "next/link";

const EXPERIENCES = [
  { name: "ERP", description: "Catalogue, inventory, purchasing, accounting and reports.", status: "Administration available" },
  { name: "POS", description: "Fast in-store checkout, registers and receipts.", status: "Not built yet" },
  { name: "Storefront", description: "Online catalogue, cart and checkout for customers.", status: "Not built yet" },
];

export default function Home() {
  return (
    <main className="flex-1">
      <header className="bg-navy text-white">
        <div className="mx-auto max-w-5xl px-4 py-12">
          <p className="text-sm font-semibold uppercase tracking-wide text-gold">Qatar</p>
          <h1 className="mt-2 text-3xl font-bold sm:text-4xl">Jhenaidah Building Materials &amp; Hardware</h1>
          <p className="mt-3 max-w-2xl text-white/80">
            One platform for stores, warehouses, wholesale accounts and online orders.
          </p>
        </div>
      </header>
      <section className="mx-auto max-w-5xl px-4 py-10">
        <h2 className="text-lg font-semibold">Planned experiences</h2>
        <ul className="mt-4 grid gap-4 sm:grid-cols-3">
          {EXPERIENCES.map((e) => (
            <li key={e.name} className="rounded-lg bg-surface p-5 shadow-sm">
              <h3 className="font-semibold text-navy">{e.name}</h3>
              <p className="mt-1 text-sm text-muted">{e.description}</p>
              <p className="mt-3 text-xs font-medium text-muted">{e.status}</p>
            </li>
          ))}
        </ul>
        <div className="mt-8 flex flex-wrap gap-3">
          <Link href="/login" className="inline-flex rounded-md bg-blue px-4 py-2 font-medium text-white hover:bg-navy">
            Staff sign in
          </Link>
          <Link
            href="/status"
            className="inline-flex rounded-md border border-border bg-surface px-4 py-2 font-medium hover:bg-background"
          >
            System status
          </Link>
        </div>
      </section>
    </main>
  );
}
