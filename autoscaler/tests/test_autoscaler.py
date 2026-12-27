"""
To run:
    pip install pytest
    pytest autoscaler/tests/ -v
"""
import os
import sys
#allowing importing autoscaler when running bytest frm root
sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))
from autoscaler import TrendAutoscaler
#replica bonds
def test_never_scales_below_min_floor():
    s = TrendAutoscaler(target_rps_per_pod=50, min_replicas=2, max_replicas=10)
    for _ in range(5):
        replicas, _ = s.decide(0.0)
    assert replicas >= 2
def test_never_scales_above_max_ceiling():
    s = TrendAutoscaler(target_rps_per_pod=10, min_replicas=1, max_replicas=5)
    replicas, _ = s.decide(1000.0)
    assert replicas <= 5

def test_steady_load_gives_expected_replicas():
    s = TrendAutoscaler(target_rps_per_pod=50, min_replicas=1, max_replicas=10)
    for _ in range(6):
        replicas, _ = s.decide(100.0)
    assert replicas == 2
def test_scales_up_when_load_rises():
    s = TrendAutoscaler(target_rps_per_pod=50, min_replicas=1, max_replicas=10)
    s.decide(20.0)
    replicas, _ = s.decide(400.0)
    assert replicas > 1
def test_linear_forecast_projects_trend():
    s = TrendAutoscaler(forecast_horizon=2)
    s.history.extend([10, 20, 30, 40, 50])
    predicted, slope = s._linear_forecast()
    assert round(slope) == 10
    assert round(predicted) == 70


#trenddetection
def test_trend_detection_fires_when_prediction_disagrees_with_live_trend():
    s = TrendAutoscaler(forecast_horizon=2)
    corrected_value, fired = s._apply_trend_detection(
        current_rps=200, predicted_rps=120, slope=20)
    assert fired is True
    assert corrected_value == 200 + 20 * 2
def test_trend_detection_stays_quiet_when_prediction_agrees():
    s = TrendAutoscaler(forecast_horizon=2)
    value, fired = s._apply_trend_detection(
        current_rps=100, predicted_rps=140, slope=20)
    assert fired is False
    assert value == 140

def test_cost_aware_scales_down_immediately():
    s = TrendAutoscaler(target_rps_per_pod=50, min_replicas=1,
                        max_replicas=10, cost_aware=True)
    s.current_replicas = 8
    replicas, _ = s.decide(10.0)
    assert replicas == 1
def test_non_cost_aware_scales_down_gradually():
    s = TrendAutoscaler(target_rps_per_pod=50, min_replicas=1,
                        max_replicas=10, cost_aware=False)
    s.current_replicas = 8
    replicas, _ = s.decide(10.0)
    assert replicas == 7
