import numpy as np
import scipy.signal as signal
import matplotlib.pyplot as plt
from matplotlib.widgets import Button
import time
import os

# This is for Arduino Control
import pyfirmata2

# Import our own Watchdog class and the threading for starting the Watchdog in its own thread
import threading
from watchdog import Watchdog

# Import for game control
import pyautogui

# Import our own IIR Filter classes
from IIR_filter import DirectFormII, IIRFilter

# Reuse our CircularBuffer class from Assignment 2 to use as the buffer for incomming data
from CircularBuffer import CircularBuffer

# ====================== Arduino Setup =======================

arduino_Fs = 500  # Sampling frequency of the Arduino
sampling_interval = 1 / arduino_Fs

# Create an instance of the Arduino
PORT =  pyfirmata2.Arduino.AUTODETECT
board = pyfirmata2.Arduino(PORT)

# ===== LED SETUP =====

LED_PIN = 8

led = board.get_pin(f'd:{LED_PIN}:o')
led.write(0)  # LED initially off

led_lock = threading.Lock()

# ====================== IMPORTANT DEFINES =======================

knock_patterns = {
    "Basic ass knock": [0.43, 0.33, 0.15, 0.43],
    "CALL NINTENDO! MARIO IS": [0.15, 0.30, 0.30, 0.15, 0.30, 0.60],

    "GAME OF THRONES": [0.333, 0.167, 0.167, 0.333, 0.333, 0.167, 0.167, 0.333],

    "TETRIS END": [0.15, 0.15, 0.30, 0.30, 0.30, 0.30]

    #"RUN! DARTH": [0.5, 0.5, 0.35, 0.15, 0.5, 0.35, 0.15],

    #"YOU'RE A LIZARD HARRY": [0.45, 0.20, 0.4, 0.6, 0.8],

}

# Allow the high-pass filter to settle before detecting knocks
filter_settling_time = 6.0
sampling_start_time = None

knock_max = 0.0
was_previous_max = False
samples_to_prev_detection = 1000

# Minimum separation between two detected knocks
# 50 ms at 400 Hz = 20 samples
min_sample_spacing = int(arduino_Fs * 0.05)

# Minimum peak amplitude required to recognise a knock
minimum_knock_voltage = 50  # mV

# Filter to store the recent detected knocks -> store last 20 time stamped knocks
knock_timestamps_buffer = CircularBuffer(20)

# ===== LED CONTROL =====

def led_worker():

    # Use the lock again
    with led_lock:
        led.write(1)      # Turn LED on
        time.sleep(2)     # Keep it on for 2 seconds
        led.write(0)      # Turn LED off

def flash_led():

    # Run separately so knock detection is not blocked -> Another thread active :D
    threading.Thread(
        target=led_worker,
        daemon=True
    ).start()

# ========================= DATA STORAGE =============================

# Use a dictionary to store the arduino filters
# Instead of filters[0] we can call filters["x"], which makes it more clear
arduino_IIR_Filters = {
    #"x": IIRFilter(filters=[])
    #"y": IIRFilter(filters=[]),
    "z": IIRFilter(filters=[])
}

#axes_names = ["x", "y", "z"]
axes_names = ["z"]

# Store the most recent x samples of each signal
# Correspond to approximately 5 seconds
recent_sample_count = arduino_Fs * 5

# Use our own CircularBuffer class to keep only the latest samples!
# Good use of pre-written and proofed code! :D
raw_data = {axis: CircularBuffer(recent_sample_count) for axis in axes_names}
filtered_data = {axis: CircularBuffer(recent_sample_count) for axis in axes_names}
time_data = {axis: CircularBuffer(recent_sample_count) for axis in axes_names}


# Prevent plotting and Arduino callbacks from accessing buffers simultaneously
# When data is being updated, don't use it for plotting!
# When plotting the data, don't update it!
# This is a shared "flag" of sorts between the main thread and the callback
data_lock = threading.Lock()

# =================== PLOTTING PREPARATION ===================

# Flag to pause and resume plotting without stopping data acquisition
plot_paused = False

# Create one window with 3 rows and 2 columns of graphs
# Left column: raw X, Y, Z
# Right column: filtered X, Y, Z
fig, axes = plt.subplots(3, 2, figsize=(14, 10))

# Store the lines so we can update their data later
raw_lines = {}
filtered_lines = {}

# Create only the Z-axis plot now -> don't need the rest of the axes

raw_lines["z"], = axes[0].plot([])
filtered_lines["z"], = axes[1].plot([])

axes[0].set_title("Z - Raw")
axes[1].set_title("Z - Filtered")

for ax in axes:
    ax.set_ylabel("Voltage (mV)")
    ax.set_xlabel("Time (s)")
    ax.grid()

# ===== ADD A PAUSE BUTTON ====

# Leave space for the pause button, and make sure the plots and nicely separated
plt.subplots_adjust(
    left=0.10,
    right=0.97,
    top=0.94,
    bottom=0.12,
    hspace=0.65,
    wspace=0.35
)

# Create the pause/resume button
button_axes = fig.add_axes([0.42, 0.02, 0.16, 0.05])
pause_button = Button(button_axes, "Pause")

# Toggle plotting whenever the button is clicked
def toggle_pause(event):

    global plot_paused

    plot_paused = not plot_paused

    if plot_paused:
        pause_button.label.set_text("Resume")
    else:
        pause_button.label.set_text("Pause")

    fig.canvas.draw_idle()
pause_button.on_clicked(toggle_pause)

def update_plots():

    # Retrieve the samples in chronological order from our circular buffers
    # Prevent the Arduino callback from modifying the buffers while we read them
    with data_lock:
        raw = raw_data["z"].get_samples()
        filtered = filtered_data["z"].get_samples()
        timestamps = time_data["z"].get_samples()

    # Avoid running this when there are no samples yet
    if len(timestamps) == 0:
        return

    # Convert timestamps to seconds relative to the current time
    current_time = time.perf_counter()
    time_axis = [t - current_time for t in timestamps]

    # Update the raw and filtered plot lines
    raw_lines["z"].set_data(time_axis, raw)
    filtered_lines["z"].set_data(time_axis, filtered)

    # Display the last 5 seconds, with 0 representing the current time
    # Makes the plot visibility nicer
    for ax in axes:
        ax.set_xlim(-5, 0)
        ax.relim()
        ax.autoscale_view(scalex=False)


# ============================== MAIN ================================

def main():

    # ======= STEP 1: Generate IIR Coefficients =======

    # Generate the SOS coefficients for 50 Hz removal
    # Make sure to convert the frequency to Nyquist normalization
    sos_50Hz = signal.butter(2, [45 / arduino_Fs * 2, 55 / arduino_Fs * 2], btype='bandstop', output='sos')

    # Remove DC for matched filter usage -> use a highpass
    sos_DC = signal.butter(2, (0.5 / arduino_Fs * 2), btype='highpass', output='sos')

    # Combine the different filters into one SOS matrix
    # Combine the matrices vertically using np.vertical stack
    sos = np.vstack((sos_DC, sos_50Hz))

    # ======= STEP 2: Create Master IIR Filter to Hold the SOS chain =======
    
    # Already use the global instances
    # Need three filters for X,Y and Z axis
    global arduino_IIR_Filters  

    # ======= STEP 3: Fill the Main Filters with Individual 2nd order Filter Instances =======

    # 2.2 Direct Form II Filter in Python 
    for axis in arduino_IIR_Filters:
        for second_order_filter in sos:
            b = second_order_filter[:3] # FIR coefficients are the first three
            a = second_order_filter[3:] # IIR coefficients are the last three

            # Create an instance of the DirectFormII filter
            df2_filter = DirectFormII(b, a)

            # Add the filter instance to the master IIR filter
            arduino_IIR_Filters[axis].filters.append(df2_filter)

    # ======= STEP 4: Sample the Arduino Signal and Apply the Filter =======

    # Setup the Arduino Pins -> Only need the Z-axis
    IMU_pins = {
        #"x": board.get_pin('a:0:i'),
        #"y": board.get_pin('a:1:i'),
        "z": board.get_pin('a:2:i')
    }

    # ======= Start the Watchdog =======
    
    global watchdog
    watchdog = Watchdog(samples_per_second= arduino_Fs, 
                        time_individual_callback=False)

    # Start watchdog monitoring on a separate thread -> makes sure watchdog is fully separate from main
    watchdog_thread = threading.Thread(
        target=watchdog.monitor_watchdog, # This is the function which runs on the separate thread
        daemon=True # Set this to be a background process, aka a Daemon
    )
    watchdog_thread.start()

    # ====== Start the callbacks for all the pins ======

    # Register the callbacks -> Need three ways to call our one universal ccallback
    # Need to use .items() for Python to return BOTH the keys and the associated values
    for axis, pin in IMU_pins.items():

        # Register the correct callback based on the axis
        pin.register_callback(
            # Use a lambda function here to create an arbitrary function which just calls the callback function with our parameters
            lambda voltage, axis=axis: Arduino_Data_Ready(voltage, axis)
        )
        pin.enable_reporting()

    # Interval in miliseconds
    # Record when acquisition begins -> wait the first x seconds for the filter to settle
    global sampling_start_time
    sampling_start_time = time.perf_counter()

    board.samplingOn(sampling_interval * 1000)

    # Enables interactive plotting
    plt.ion() 

    # Open the graph window without stopping the Python program
    plt.show(block=False)
    
    try:
        # Keep updating until the user closes the graph window
        # Main running WHILE loop!
        while plt.fignum_exists(fig.number):

            # Stop the program if the watchdog detects a problem
            if watchdog.expired.is_set():
                raise TimeoutError("Watchdog expired!")

            # Only update the graphs when plotting is not paused
            if not plot_paused:
                update_plots()

            # Keep processing GUI events so the pause button remains responsive
            plt.pause(0.05)

    finally:
        # Close the Arduino connection when the program finishes
        board.exit()
        led.write(0) # Turn off LED



# ====================== KNOCK DETECTION ======================

def detect_knock(
    filter_output_sample,
    min_sample_spacing,
    was_previous_max,
    samples_to_prev_detection,
    previous_max_value,
    minimum_knock_voltage=40
):
    """
    Detect knocks using an adaptive maximum and falling-edge detection.
    """

    knock_detected = 0

    # Use absolute amplitude to detect positive and negative vibrations
    sample = abs(filter_output_sample)

    # Gradually decay the previous maximum
    max_value = previous_max_value * 0.98

    # Update the maximum when a larger amplitude is received
    if sample > max_value:

        max_value = sample
        was_previous_max = True

    # Detect the falling edge after a local maximum
    elif sample < max_value and was_previous_max:

        # Only detect if sufficient time has passed since the last knock
        # and the maximum amplitude exceeds the minimum threshold
        if (
            samples_to_prev_detection >= min_sample_spacing
            and max_value >= minimum_knock_voltage
        ):
            knock_detected = 1

        # Prevent the same maximum from being detected twice
        was_previous_max = False

    return knock_detected, max_value, was_previous_max

# ====================== KNOCK PATTERN MONITORING THREAD ======================

def monitor_knock_patterns(knock_buffer, tolerance_milliseconds=120):

    # Safely retrieve the latest knock timestamps
    with data_lock:
        timestamps = list(knock_buffer.get_samples())

    # Compare recent knocks against each pattern
    for person, pattern in knock_patterns.items():

        # Number of knocks required
        n = len(pattern) + 1

        if len(timestamps) < n:
            continue

        # Get the most recent knocks
        recent_knocks = timestamps[-n:]

        # Calculate intervals between consecutive knocks
        intervals = np.diff(recent_knocks)

        # Compare intervals with the expected pattern
        if np.all(
            np.abs(intervals - pattern) <= tolerance_milliseconds / 1000
        ):

            print(f"{person} detected!")

            # Turn the LED on for 2 seconds
            flash_led()

            # Stop checking other patterns
            return

def Arduino_Data_Ready(voltage, axis):

    # Start the callback watchdog 
    watchdog.pet_watchdog_on_callback_start()

    # Read and store the raw voltage
    # Arduino returns a normalized ADC reading between 0 - 1, need to scale to VREF = 5V
    # The voltage is now miliVolts
    arduino_raw_voltage = voltage * 5000.0 

    # Calculate and store the right voltage as per X, Y or Z
    # The updated code only needs z-axis
    filtered_voltage = arduino_IIR_Filters[axis].dofilter(arduino_raw_voltage)

    # ==== Update the real-time plotting ====

    # Write the raw, filtered and timestamp values together
    # ---> use the data_lock to make sure that the plotting in the Main thread doesn't read the data during writting
    # useful from the "threading" library!
    with data_lock:
        raw_data[axis].append(arduino_raw_voltage)
        filtered_data[axis].append(filtered_voltage)
        time_data[axis].append(time.perf_counter())

    # ==== Apply the knock detection ====

    global knock_max, was_previous_max, samples_to_prev_detection

    # Ignore knock detection during the first x seconds
    # The filters still process incoming samples to remove the initial DC transient
    if axis == "z" and time.perf_counter() - sampling_start_time >= filter_settling_time:

        # Count samples since the last detected knock
        samples_to_prev_detection += 1

        # Apply the adaptive peak detection algorithm
        knock_detected, knock_max, was_previous_max = detect_knock(
            filtered_voltage,
            min_sample_spacing,
            was_previous_max,
            samples_to_prev_detection,
            knock_max,
            minimum_knock_voltage
        )

        # A new knock has been detected
        if knock_detected:

            # Reset the counter
            samples_to_prev_detection = 0

            # Store the timestamp of the detected knock
            with data_lock:
                knock_timestamps_buffer.append(time.perf_counter())

            # Run pattern recognition ONCE in a separate thread
            pattern_thread = threading.Thread(
                target=monitor_knock_patterns,
                args=(knock_timestamps_buffer,),
                daemon=True
            )
            pattern_thread.start()

            print("KNOCK!")

    # End of Callback
    watchdog.end_of_callback()


if __name__ == "__main__":
    main()