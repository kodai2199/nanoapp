# Homebrew formula for NanoApp. scripts/package_manifests.py fills in the version, url and sha256;
# the release job pushes the result to kodai2199/homebrew-nanoapp (Formula/nanoapp.rb).
class Nanoapp < Formula
  desc "Desktop app for lab work: instruments, experiments and analyses as plugins"
  homepage "https://github.com/kodai2199/nanoapp"
  url "@URL@"
  version "@VERSION@"
  sha256 "@SHA256@"
  license "GPL-3.0-or-later"

  # The zip carries its own Python, Qt and plugin environments; only Apple silicon is built.
  depends_on arch: :arm64
  depends_on :macos

  def install
    libexec.install Dir["*"]
    # The release has one zip per system, saying "zip"; this formula says who updates it.
    (libexec/"install.toml").unlink
    (libexec/"install.toml").write "kind = \"brew\"\n"
    # The launcher finds its own folder through symlinks.
    bin.install_symlink libexec/"NanoApp.command" => "nanoapp"
  end

  def caveats
    <<~EOS
      Run this once to put NanoApp in ~/Applications and Launchpad:
        nanoapp --shortcuts
    EOS
  end

  test do
    assert_match version.to_s, shell_output("#{bin}/nanoapp --version")
  end
end
