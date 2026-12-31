import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { render, screen } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { afterEach, expect, it, vi } from "vitest";

import { RegisterForm } from "./register-form";

afterEach(() => vi.unstubAllGlobals());

function show(invitation?: { token: string; email: string }) {
  render(
    <QueryClientProvider client={new QueryClient()}>
      <RegisterForm invitation={invitation} />
    </QueryClientProvider>,
  );
}

it("shows a server error on the field it belongs to, once", async () => {
  const message = "An account with this email already exists.";
  vi.stubGlobal(
    "fetch",
    vi.fn(async () =>
      Response.json({ error: { code: "email_taken", message, fields: { email: message } } }, { status: 409 }),
    ),
  );
  show();
  const user = userEvent.setup();
  await user.type(screen.getByLabelText("Your name"), "Ana");
  await user.type(screen.getByLabelText("Work email"), "ana@example.com");
  await user.type(screen.getByLabelText("Workspace name"), "Acme");
  await user.type(screen.getByLabelText("Password"), "correct horse battery");
  await user.click(screen.getByRole("button", { name: "Create account" }));

  expect(await screen.findAllByText(message)).toHaveLength(1);
  expect(screen.getByLabelText("Work email")).toBeInvalid();
  expect(screen.getByLabelText("Work email")).toHaveAccessibleDescription(message);
  expect(screen.getByRole("button", { name: "Create account" })).toBeEnabled();
});

it("locks the email and hides the workspace name for invitations", () => {
  show({ token: "t", email: "cal@example.com" });
  expect(screen.getByLabelText("Work email")).toHaveValue("cal@example.com");
  expect(screen.getByLabelText("Work email")).toHaveAttribute("readonly");
  expect(screen.queryByLabelText("Workspace name")).not.toBeInTheDocument();
});
