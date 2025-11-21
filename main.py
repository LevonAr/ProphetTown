from textual.app import App, ComposeResult
from textual.widgets import Input, Static
import requests
from bs4 import BeautifulSoup
from urllib.parse import urljoin
from typing import Optional, Tuple
import sys
import subprocess


BASE_URL = "https://server-66-113-234-189.da.direct/century-dictionary.com/html/wnph-chw.php"


def searchWord(word: str) -> Tuple[str, Optional[str]]:
    """
    Call the dictionary search, follow a specific result link, then follow
    a frame that contains an image and download that image.

    Returns:
        A tuple of (status_message, image_path_or_None).
    """
    word = word.strip()
    if not word:
        return "Please enter a non-empty word.", None

    try:
        # First request: search page
        search_response = requests.get(BASE_URL, params={"query": word}, timeout=10)
        search_response.raise_for_status()
    except requests.RequestException as exc:
        return f"Error calling search API: {exc}", None

    html = search_response.text

    try:
        # Parse HTML and extract the second <a> inside the first <dd>
        soup = BeautifulSoup(html, "html.parser")
        first_dd = soup.find("dd")
        if first_dd is None:
            return "No <dd> element found in search results.", None

        links = first_dd.find_all("a")
        if len(links) < 2:
            return "Less than two <a> links found in the first <dd>.", None

        second_href = links[1].get("href")
        if not second_href:
            return "Second <a> tag has no href attribute.", None

        # Build absolute URL for the second request
        detail_url = urljoin(BASE_URL, second_href)
    except Exception as exc:
        return f"Error parsing search HTML: {exc}", None

    try:
        # Second request: follow the extracted link to the detail page
        detail_response = requests.get(detail_url, timeout=10)
        detail_response.raise_for_status()
    except requests.RequestException as exc:
        return f"Error calling detail page: {exc}", None

    detail_html = detail_response.text

    try:
        # From the detail HTML, get the frame that contains the image.
        soup_detail = BeautifulSoup(detail_html, "html.parser")
        frame = soup_detail.find("frame", {"name": "twindow"})
        if frame is None:
            return 'No <frame name="twindow"> found on detail page.', None

        frame_src = frame.get("src")
        if not frame_src:
            return 'Frame "twindow" has no src attribute.', None

        frame_url = urljoin(detail_url, frame_src)
    except Exception as exc:
        return f"Error parsing detail HTML for frame URL: {exc}", None

    try:
        # Third request: fetch the frame page that contains the djvu2jpg <img>.
        frame_response = requests.get(frame_url, timeout=10)
        frame_response.raise_for_status()
    except requests.RequestException as exc:
        return f"Error calling frame page: {exc}", None

    frame_html = frame_response.text

    try:
        # From the frame HTML, find the djvu2jpg <img> element (single image we care about).
        soup_frame = BeautifulSoup(frame_html, "html.parser")

        # Prefer an <img> whose src contains djvu2jpg.php and format=image.
        image_tag = soup_frame.find(
            "img",
            src=lambda s: s and "djvu2jpg.php" in s and "format=image" in s,
        )

        # Fallback: any <img> whose src contains djvu2jpg.php.
        if image_tag is None:
            image_tag = soup_frame.find(
                "img",
                src=lambda s: s and "djvu2jpg.php" in s,
            )

        if image_tag is None:
            return "No djvu2jpg <img> tag found on frame page.", None

        img_src = image_tag.get("src")
        if not img_src:
            return "Found djvu2jpg <img> but it has no src attribute.", None

        image_url = urljoin(frame_url, img_src)
    except Exception as exc:
        return f"Error parsing frame HTML for djvu2jpg image URL: {exc}", None

    try:
        # Final request: fetch the image (or image-like URL)
        image_response = requests.get(image_url, timeout=10)
        image_response.raise_for_status()
    except requests.RequestException as exc:
        return f"Fetched detail page, but failed to fetch image: {exc}", None

    # Decide a file extension based on content type
    content_type = image_response.headers.get("Content-Type", "")
    ext = ".jpg"
    if "png" in content_type:
        ext = ".png"
    elif "jpeg" in content_type or "jpg" in content_type:
        ext = ".jpg"
    elif "gif" in content_type:
        ext = ".gif"

    image_path = f"downloaded_image{ext}"
    try:
        with open(image_path, "wb") as f:
            f.write(image_response.content)
    except OSError as exc:
        return f"Downloaded image bytes but failed to save file: {exc}", None

    # Simple user-facing message for the Textual UI.
    message = f"Image Retrieved Successfully (saved to {image_path})"
    return message, image_path


class TrueFalseApp(App):
    """A simple Textual app that sends the input word to the API and downloads an image."""

    CSS = """
    Screen {
        align: center middle;
    }

    #container {
        width: 80%;
        height: auto;
        border: solid green;
        padding: 2;
    }

    #result {
        content-align: left top;
    }
    """

    def compose(self) -> ComposeResult:
        """Create widgets."""
        with Static(id="container"):
            yield Static(
                "Type a word and press Enter.\n"
                "The app will call the dictionary API, download an image (if found),\n"
                "and on macOS will try to open it in Preview.",
            )
            yield Input(placeholder="Enter word here...", id="input")
            # Disable markup so we can safely display arbitrary debug text / binary previews.
            yield Static("Response will appear here.", id="result", markup=False)

    def on_input_submitted(self, event: Input.Submitted) -> None:
        """Handle the Enter key on the input: call searchWord, then try to open the image in Preview."""
        word = event.value
        result_text, image_path = searchWord(word)
        result_widget = self.query_one("#result", Static)
        result_widget.update(result_text)

        # If we successfully downloaded an image, try to open it in Preview on macOS.
        if image_path and sys.platform == "darwin":
            try:
                subprocess.run(["open", image_path], check=False)
            except Exception:
                # Ignore any failure; the user still sees the path in the result text.
                pass


if __name__ == "__main__":
    app = TrueFalseApp()
    app.run()


