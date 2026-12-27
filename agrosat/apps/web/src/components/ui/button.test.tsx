import { render, screen } from "@testing-library/react";
import { describe, expect, it } from "vitest";

import { Button } from "./button";

describe("Button", () => {
  it("renders a button with its content", () => {
    render(<Button>Get started</Button>);
    expect(screen.getByRole("button", { name: "Get started" })).toBeInTheDocument();
  });

  it("applies the destructive variant class", () => {
    render(<Button variant="destructive">Delete</Button>);
    const button = screen.getByRole("button", { name: "Delete" });
    expect(button.className).toContain("bg-destructive");
  });

  it("renders as a link when asChild is used", () => {
    render(
      <Button asChild>
        <a href="/docs">Documentation</a>
      </Button>
    );
    expect(screen.getByRole("link", { name: "Documentation" })).toBeInTheDocument();
  });
});
