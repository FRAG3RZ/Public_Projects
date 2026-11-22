
import numpy as np
import scipy.signal as signal
import matplotlib.pyplot as plt
import os

# Import our files
from IIR_filter import IIRFilter, DirectFormII

Output_Directory = "Output_Files/"

# ========== TEST 1: TIME-DOMAIN RESPONSE ==========

def test_time_domain():

    # Set sampling rate to a realistic 250 Hz
    Fs = 250

    # Design the same filters used in our Arduino project -> DC and 50 Hz Removal
    sos_highpass = signal.butter(
        2, 0.5, btype="highpass", fs=Fs, output="sos"
    )

    sos_bandstop = signal.butter(
        2, [45, 55], btype="bandstop", fs=Fs, output="sos"
    )

    # Combine both filters into one SOS chain
    sos = np.vstack((sos_highpass, sos_bandstop))

    # Create our own IIR filter
    my_filter = IIRFilter(filters=[])

    # Add each second-order section to our filter
    for section in sos:

        b = section[:3]
        a = section[3:]

        my_filter.filters.append(DirectFormII(b, a))

    # Create an impulse: first sample is 1, remaining samples are 0
    impulse = np.zeros(500)
    impulse[0] = 1

    # Get expected output using SciPy for comparison only
    expected_output = signal.sosfilt(sos, impulse)

    # Apply our filter one sample at a time
    actual_output = []
    for sample in impulse:
        output = my_filter.dofilter(sample)
        actual_output.append(output)

    # Calculate the largest difference between our filter and SciPy
    error = np.max(np.abs(actual_output - expected_output))

    # Plot our filter output against the SciPy reference
    time_axis = np.arange(len(impulse)) / Fs

    plt.figure(figsize=(10, 5))

    plt.plot(time_axis, expected_output, label="SciPy Reference")
    plt.plot(time_axis, actual_output, "--", label="Our Direct Form II")

    plt.title("IIR Filter - Impulse Response")
    plt.xlabel("Time (s)")
    plt.ylabel("Amplitude")
    plt.legend()
    plt.grid()
    plt.tight_layout()

    # Save as vector graphics for the assignment report
    plt.savefig(Output_Directory + "IIR_Impulse_Response.svg")

    plt.show()

    print("Time-domain maximum error:", error)

    # Check if our filter produces the correct output
    if error < 0.000001:
        print("Time-domain test: PASSED")
    else:
        print("Time-domain test: FAILED")


# ========== TEST 2: FREQUENCY RESPONSE ==========

def test_frequency_response():

    # Set sampling rate to a realistic 250 Hz
    Fs = 250

    # Design our 50 Hz bandstop filter
    sos = signal.butter(
        2, [45, 55], btype="bandstop",
        fs=Fs, output="sos"
    )

    # Create our own IIR filter
    my_filter = IIRFilter(filters=[])

    for section in sos:

        b = section[:3]
        a = section[3:]

        my_filter.filters.append(DirectFormII(b, a))

    # Generate a 50 Hz sine wave lasting 5 seconds
    time_axis = np.arange(0, 5, 1 / Fs)
    input_signal = np.sin(2 * np.pi * 50 * time_axis)

    # Apply our filter one sample at a time
    filtered_signal = []

    for sample in input_signal:
        output = my_filter.dofilter(sample)
        filtered_signal.append(output)

    # Convert the output to a NumPy array
    filtered_signal = np.array(filtered_signal)

    # Ignore the first second when measuring the remaining amplitude
    settled_signal = filtered_signal[Fs:]

    # Plot original and filtered 50 Hz sine wave
    plt.figure(figsize=(10, 5))

    plt.plot(time_axis, input_signal, label="Original 50 Hz")
    plt.plot(time_axis, filtered_signal, label="Filtered 50 Hz")

    plt.title("50 Hz Bandstop Filter Test")
    plt.xlabel("Time (s)")
    plt.ylabel("Amplitude")
    plt.legend()
    plt.grid()

    # Zoom in to the first second
    plt.xlim(0, 1)

    plt.tight_layout()

    # Save the graph
    plt.savefig(Output_Directory + "IIR_50Hz_Bandstop.svg")

    plt.show()

    # Measure the largest remaining amplitude after it has settled
    output_amplitude = np.max(np.abs(settled_signal))

    print("50 Hz output amplitude:", output_amplitude)

    # The filter should strongly attenuate 50 Hz
    if output_amplitude < 0.01:
        print("Frequency-response test: PASSED")
    else:
        print("Frequency-response test: FAILED")

# ========== RUN ALL TESTS ==========

if __name__ == "__main__":

    # Create the folder if it doesn't already exist
    os.makedirs(Output_Directory, exist_ok=True)

    test_time_domain()

    print("----------------------------")

    test_frequency_response()
    
