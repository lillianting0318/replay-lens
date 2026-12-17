from moments import detect_moments

T0 = 1_000_000


def snapshot():
    # <html><body><button id=10>Apply</button><input id=12></body></html>
    return {"type": 2, "timestamp": T0, "data": {"node": {
        "type": 0, "id": 1, "childNodes": [
            {"type": 2, "id": 2, "tagName": "html", "attributes": {}, "childNodes": [
                {"type": 2, "id": 3, "tagName": "body", "attributes": {}, "childNodes": [
                    {"type": 2, "id": 10, "tagName": "button", "attributes": {}, "childNodes": [
                        {"type": 3, "id": 11, "textContent": "Apply"}]},
                    {"type": 2, "id": 12, "tagName": "input", "attributes": {}, "childNodes": []},
                    {"type": 2, "id": 20, "tagName": "div", "attributes": {}, "childNodes": [
                        {"type": 3, "id": 21, "textContent": "Total $45.00"}]},
                    {"type": 2, "id": 30, "tagName": "button", "attributes": {}, "childNodes": [
                        {"type": 2, "id": 31, "tagName": "span", "attributes": {}, "childNodes": [
                            {"type": 3, "id": 32, "textContent": "Pay"}]}]},
                    {"type": 2, "id": 40, "tagName": "label", "attributes": {}, "childNodes": [
                        {"type": 3, "id": 41, "textContent": "Expiry"}]},
                    {"type": 2, "id": 50, "tagName": "div", "attributes": {"role": "button"}, "childNodes": [
                        {"type": 3, "id": 51, "textContent": "Menu"}]},
                ]}]}]}}}


def click(ts, node=10, x=100, y=100):
    return {"type": 3, "timestamp": T0 + ts, "data": {"source": 2, "type": 2, "id": node, "x": x, "y": y}}


def mutation(ts):
    return {"type": 3, "timestamp": T0 + ts, "data": {"source": 0, "adds": [], "removes": [], "texts": [], "attributes": []}}


def move(ts):
    return {"type": 3, "timestamp": T0 + ts, "data": {"source": 1, "positions": []}}


def error(ts, msg="Boom"):
    return {"type": 6, "timestamp": T0 + ts,
            "data": {"plugin": "rrweb/console@1", "payload": {"level": "error", "payload": [f'"{msg}"']}}}


def types(moments):
    return [m["type"] for m in moments]


def test_rage_click():
    ms = detect_moments([snapshot(), click(100), click(300), click(500), click(700)])
    assert types(ms) == ["rage_click"]
    assert "4 clicks on 'Apply'" in ms[0]["label"]
    assert len(ms[0]["evidence_event_ids"]) == 4


def test_two_fast_clicks_are_not_rage():
    ms = detect_moments([snapshot(), click(100), mutation(150), click(300), mutation(350)])
    assert "rage_click" not in types(ms)


def test_spread_out_clicks_are_not_rage():
    ms = detect_moments([snapshot(), click(100, x=0), mutation(150), click(200, x=200), mutation(250),
                         click(300, x=400), mutation(350)])
    assert "rage_click" not in types(ms)


def test_dead_click():
    ms = detect_moments([snapshot(), click(1000), move(3000)])
    assert types(ms) == ["dead_click"]
    assert ms[0]["offset_ms"] == 1000 and "'Apply'" in ms[0]["label"]


def test_click_with_response_is_not_dead():
    assert detect_moments([snapshot(), click(1000), mutation(1200)]) == []


def test_late_response_still_counts_as_dead():
    ms = detect_moments([snapshot(), click(1000), mutation(1800)])
    assert types(ms) == ["dead_click"]


def test_click_on_input_is_not_dead():
    assert detect_moments([snapshot(), click(1000, node=12)]) == []


def test_error_is_linked_to_the_click_before_it():
    ms = detect_moments([snapshot(), click(1000), error(1050, "PaymentService: gateway timeout")])
    assert types(ms) == ["error"]  # not also a dead click
    assert "after clicking 'Apply'" in ms[0]["label"]
    assert ms[0]["evidence_event_ids"] == [1, 2]


def test_idle():
    ms = detect_moments([snapshot(), move(1000), move(13_000)])
    assert types(ms) == ["idle"]
    assert ms[0]["duration_ms"] == 12_000


def test_short_pause_is_not_idle():
    assert detect_moments([snapshot(), move(1000), move(9000)]) == []


def test_empty_session():
    assert detect_moments([]) == []


# ---- v2 rules ----

def test_click_on_non_interactive_element_can_be_dead():
    # Users click things that look clickable; a click on a plain <div> with no response counts.
    assert types(detect_moments([snapshot(), click(1000, node=20)])) == ["dead_click"]


def test_v2_click_on_span_inside_button_counts_as_the_button():
    ms = detect_moments([snapshot(), click(1000, node=31)])
    assert types(ms) == ["dead_click"] and "'Pay'" in ms[0]["label"]


def test_v2_role_button_is_clickable():
    assert types(detect_moments([snapshot(), click(1000, node=50)])) == ["dead_click"]


def test_v2_repeated_dead_clicks_are_merged():
    ms = detect_moments([snapshot(), click(1000), click(3000), click(6000)])
    assert types(ms) == ["dead_click"]
    assert ms[0]["offset_ms"] == 1000 and len(ms[0]["evidence_event_ids"]) == 3
    assert "3 dead clicks" in ms[0]["label"]


def test_v2_dead_clicks_far_apart_stay_separate():
    ms = detect_moments([snapshot(), click(1000), click(7000)])
    assert types(ms) == ["dead_click", "dead_click"]


def test_v2_dead_clicks_on_different_buttons_stay_separate():
    ms = detect_moments([snapshot(), click(1000, node=10), click(2000, node=30)])
    assert types(ms) == ["dead_click", "dead_click"]


def test_v2_fast_clicks_in_input_are_not_rage():
    ms = detect_moments([snapshot(), click(100, node=12), click(200, node=12), click(300, node=12)])
    assert "rage_click" not in types(ms)


def test_fast_clicks_on_label_are_rage():
    ms = detect_moments([snapshot(), click(100, node=40), click(200, node=40), click(300, node=40)])
    assert types(ms) == ["rage_click"]


def test_v2_rage_on_blank_area_still_counts():
    ms = detect_moments([snapshot(), click(100, node=20), click(200, node=20), click(300, node=20)])
    assert types(ms) == ["rage_click"]


def test_v22_burst_mixing_label_and_input_is_rage():
    # Clicking a label moves focus into its input, so later clicks of the same burst land on the input.
    ms = detect_moments([snapshot(), click(100, node=40), click(250, node=12), click(400, node=12),
                         click(550, node=40)])
    assert types(ms) == ["rage_click"]
    assert "'Expiry'" in ms[0]["label"] and len(ms[0]["evidence_event_ids"]) == 4
