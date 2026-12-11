"use client";

import { keepPreviousData, useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import Link from "next/link";
import { useRouter } from "next/navigation";
import { useState } from "react";

import { Pager, usePageInRange } from "@/components/erp/pager";
import {
  Badge,
  Button,
  Card,
  EmptyState,
  ErrorNotice,
  Field,
  Input,
  Loading,
  PageHeader,
  Select,
  Table,
  Td,
} from "@/components/ui";
import { api, type Paginated } from "@/lib/api";
import { useBranches } from "@/lib/catalog";
import { qatarToday } from "@/lib/delivery";
import { currentBranch, type Employee } from "@/lib/hr";
import { canOrganizationWide } from "@/lib/permissions";
import { useMe } from "@/lib/session";
import { useUrlPage, useUrlState, useUrlText } from "@/lib/url-state";

export default function EmployeesPage() {
  const { data: me } = useMe();
  const [search, setSearch] = useUrlText("q");
  const [status, setStatus] = useUrlState("status", "active");
  const [branch, setBranch] = useUrlState("branch");
  const [page, setPage] = useUrlPage();
  const branches = useBranches();
  const params: Record<string, string> = { page: String(page) };
  if (search.trim()) params.q = search.trim();
  if (status) params.status = status;
  if (branch) params.branch = branch;
  const list = useQuery({ placeholderData: keepPreviousData,
    queryKey: ["employees", params],
    queryFn: () => api<Paginated<Employee>>("/employees/", { params }),
  });
  usePageInRange(list, page, setPage);
  const reset = (fn: (v: string) => void) => (v: string) => {
    fn(v);
    setPage(1);
  };
  return (
    <>
      <PageHeader
        title="Employees"
        description="Staff records and the branches they work in. Branch staff see their own branch; personal details are for HR; pay is for payroll staff."
      />
      {canOrganizationWide(me, "employees.manage") ? <NewEmployee /> : null}
      <div className="mt-6">
        <Card title="Staff">
          <div className="mb-3 flex flex-wrap items-end gap-3">
            <Field label="Search" htmlFor="emp-search">
              <Input
                id="emp-search"
                value={search}
                onChange={(e) => reset(setSearch)(e.target.value)}
              />
            </Field>
            <Field label="Branch" htmlFor="emp-branch">
              <Select
                id="emp-branch"
                value={branch}
                onChange={(e) => reset(setBranch)(e.target.value)}
              >
                <option value="">All I can see</option>
                {(branches.data ?? []).map((b) => (
                  <option key={b.id} value={b.id}>
                    {b.code} · {b.name}
                  </option>
                ))}
              </Select>
            </Field>
            <Field label="Status" htmlFor="emp-status">
              <Select
                id="emp-status"
                value={status}
                onChange={(e) => reset(setStatus)(e.target.value)}
              >
                <option value="active">Working</option>
                <option value="left">Left</option>
                <option value="">All</option>
              </Select>
            </Field>
          </div>
          {list.isPending ? (
            <Loading />
          ) : list.error ? (
            <ErrorNotice error={list.error} />
          ) : list.data.results.length === 0 ? (
            <EmptyState>No employees match.</EmptyState>
          ) : (
            <>
              <Table stale={list.isPlaceholderData}
                head={["Number", "Name", "Job", "Branch", "Since", "Status"]}
              >
                {list.data.results.map((e) => (
                  <tr key={e.id}>
                    <Td className="font-mono text-xs">
                      <Link
                        className="text-blue hover:underline"
                        href={`/erp/employees/${e.id}`}
                      >
                        {e.number}
                      </Link>
                    </Td>
                    <Td>
                      {e.full_name}
                      {e.full_name_ar ? (
                        <span className="block text-xs text-muted" dir="rtl">
                          {e.full_name_ar}
                        </span>
                      ) : null}
                    </Td>
                    <Td className="text-xs">
                      {e.job_title}
                      {e.department_name ? (
                        <span className="block text-muted">
                          {e.department_name}
                        </span>
                      ) : null}
                    </Td>
                    <Td className="text-xs">
                      {currentBranch(e)?.branch_code ?? "—"}
                    </Td>
                    <Td className="text-xs">{e.hire_date}</Td>
                    <Td>
                      <Badge
                        tone={e.status === "active" ? "success" : "neutral"}
                      >
                        {e.status_label}
                      </Badge>
                    </Td>
                  </tr>
                ))}
              </Table>
              <Pager page={page} count={list.data.count} onChange={setPage} />
            </>
          )}
        </Card>
      </div>
    </>
  );
}

const EMPTY = {
  full_name: "",
  full_name_ar: "",
  job_title: "",
  branch: "",
  hire_date: "",
  phone: "",
  email: "",
  national_id: "",
  bank_iban: "",
};

function NewEmployee() {
  const router = useRouter();
  const client = useQueryClient();
  const branches = useBranches();
  const [form, setForm] = useState({ ...EMPTY, hire_date: qatarToday() });
  const set = (k: keyof typeof EMPTY) => (e: { target: { value: string } }) =>
    setForm((f) => ({ ...f, [k]: e.target.value }));
  const create = useMutation({
    mutationFn: () =>
      api<Employee>("/employees/", { method: "POST", body: form }),
    onSuccess: (e) => {
      client.invalidateQueries({ queryKey: ["employees"] });
      router.push(`/erp/employees/${e.id}`);
    },
  });
  const valid =
    form.full_name.trim() &&
    form.job_title.trim() &&
    form.branch &&
    form.hire_date;
  return (
    <Card title="Add an employee">
      <div className="grid gap-3 sm:grid-cols-3">
        <Field label="Full name" htmlFor="new-emp-name">
          <Input
            id="new-emp-name"
            value={form.full_name}
            onChange={set("full_name")}
          />
        </Field>
        <Field label="Name in Arabic" htmlFor="new-emp-name-ar">
          <Input
            id="new-emp-name-ar"
            dir="rtl"
            value={form.full_name_ar}
            onChange={set("full_name_ar")}
          />
        </Field>
        <Field label="Job title" htmlFor="new-emp-job">
          <Input
            id="new-emp-job"
            value={form.job_title}
            onChange={set("job_title")}
          />
        </Field>
        <Field label="Works at" htmlFor="new-emp-branch">
          <Select
            id="new-emp-branch"
            value={form.branch}
            onChange={set("branch")}
          >
            <option value="">Choose a branch</option>
            {(branches.data ?? []).map((b) => (
              <option key={b.id} value={b.id}>
                {b.code} · {b.name}
              </option>
            ))}
          </Select>
        </Field>
        <Field label="Hire date" htmlFor="new-emp-hired">
          <Input
            id="new-emp-hired"
            type="date"
            value={form.hire_date}
            onChange={set("hire_date")}
          />
        </Field>
        <Field label="Phone" htmlFor="new-emp-phone">
          <Input
            id="new-emp-phone"
            inputMode="tel"
            value={form.phone}
            onChange={set("phone")}
          />
        </Field>
        <Field label="Email" htmlFor="new-emp-email">
          <Input
            id="new-emp-email"
            type="email"
            value={form.email}
            onChange={set("email")}
          />
        </Field>
        <Field label="ID number" htmlFor="new-emp-id" hint="Only HR sees it">
          <Input
            id="new-emp-id"
            value={form.national_id}
            onChange={set("national_id")}
          />
        </Field>
        <Field
          label="Bank account (IBAN)"
          htmlFor="new-emp-iban"
          hint="Only HR sees it"
        >
          <Input
            id="new-emp-iban"
            className="font-mono"
            value={form.bank_iban}
            onChange={set("bank_iban")}
          />
        </Field>
      </div>
      <div className="mt-3">
        <Button
          disabled={!valid || create.isPending}
          onClick={() => create.mutate()}
        >
          Add employee
        </Button>
      </div>
      <ErrorNotice error={create.error} />
    </Card>
  );
}
