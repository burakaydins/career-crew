from app.report import changes

ORIGINAL = "## Deneyim\n- API yazdım.\n## Beceriler\n- Swift, SwiftUI, UIKit, Git\n"


def test_regrouped_skills_are_not_changes():
    new = "## Deneyim\n- API yazdım.\n## Beceriler\n- **iOS:** Swift, SwiftUI, UIKit\n- **Araçlar:** Git\n"
    assert changes(ORIGINAL, new) == ([], [])


def test_added_and_removed_skills_are_listed_one_by_one():
    new = "## Deneyim\n- API yazdım.\n## Beceriler\n- Swift, SwiftUI, Kotlin, Git\n"
    assert changes(ORIGINAL, new) == (["- Beceri: Kotlin"], ["- Beceri: UIKit"])


def test_changed_bullets_are_still_listed():
    new = ORIGINAL.replace("API yazdım.", "REST API yazdım.")
    assert changes(ORIGINAL, new) == (["- REST API yazdım."], ["- API yazdım."])
