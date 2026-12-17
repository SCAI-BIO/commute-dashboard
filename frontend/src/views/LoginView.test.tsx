import { fireEvent, render, screen } from "@testing-library/react";
import { describe, expect, it, vi } from "vitest";

import { LoginView } from "./LoginView";

const defaults = {
  isLoginSubmitting: false,
  loginError: null,
  onLogin: vi.fn()
};

describe("LoginView", () => {
  it("renders the login sheet with the username prefilled", () => {
    render(<LoginView {...defaults} />);
    expect(screen.getByRole("heading", { name: "Dashboard login" })).toBeInTheDocument();
    expect(screen.getByLabelText("Username")).toHaveValue("dashboard-user");
  });

  it("submits the entered credentials", () => {
    const onLogin = vi.fn(async () => {});
    render(<LoginView {...defaults} onLogin={onLogin} />);

    fireEvent.change(screen.getByLabelText("Username"), { target: { value: "clinician" } });
    fireEvent.change(screen.getByLabelText("Password"), { target: { value: "s3cret" } });
    fireEvent.click(screen.getByRole("button", { name: "Sign in" }));

    expect(onLogin).toHaveBeenCalledWith("clinician", "s3cret");
  });

  it("shows the login error", () => {
    render(<LoginView {...defaults} loginError="Backend API error (401): Invalid credentials." />);
    expect(screen.getByText("Backend API error (401): Invalid credentials.")).toBeInTheDocument();
  });

  it("disables the form and shows progress while submitting", () => {
    render(<LoginView {...defaults} isLoginSubmitting />);
    const button = screen.getByRole("button", { name: "Signing in…" });
    expect(button).toBeDisabled();
    expect(screen.getByLabelText("Username")).toBeDisabled();
  });
});
