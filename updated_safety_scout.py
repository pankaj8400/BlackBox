import gi
gi.require_version('Gst', '1.0')
from gi.repository import Gst, GLib
import os
import argparse
import multiprocessing
import numpy as np
import setproctitle
import cv2
import time
import random
import datetime
import hailo
from hailo_rpi_common import (
    get_default_parser,
    QUEUE,
    get_caps_from_pad,
    get_numpy_from_buffer,
    GStreamerApp,
    app_callback_class,
)


# -----------------------------------------------------------------------------------------------
# User-defined class to be used in the callback function
# -----------------------------------------------------------------------------------------------
# Inheritance from the app_callback_class
class user_app_callback_class(app_callback_class):
    def __init__(self):
        super().__init__()
        self.new_variable = 42  # New variable example

    def new_function(self):  # New function example
        return "The meaning of life is: "

# -----------------------------------------------------------------------------------------------
# User-defined callback function
# -----------------------------------------------------------------------------------------------
tracker_id = {}

def add_tracker_id(new_id):
    if new_id not in tracker_id:
        tracker_id[new_id] = True  # You can store any value, here we're just using True
        print(f"Added new ID: {new_id}")
        return False
    else:
        print(f"ID {new_id} is already in the tracker.")
        return True

# This is the callback function that will be called when data is available from the pipeline
def app_callback(pad, info, user_data):
    # Get the GstBuffer from the probe info
    buffer = info.get_buffer()
    # Check if the buffer is valid
    if buffer is None:
        return Gst.PadProbeReturn.OK

    # Using the user_data to count the number of frames
    user_data.increment()
    string_to_print = f"Frame count: {user_data.get_count()}\n"

    # Get the caps from the pad
    format, width, height = get_caps_from_pad(pad)

    # If the user_data.use_frame is set to True, we can get the video frame from the buffer
    frame = None
    if user_data.use_frame and format is not None and width is not None and height is not None:
        # Get video frame
        frame = get_numpy_from_buffer(buffer, format, width, height)
        

    # Get the detections from the buffer
    roi = hailo.get_roi_from_buffer(buffer)
    detections = roi.get_objects_typed(hailo.HAILO_DETECTION)
    n = len(detections)

    #stream_id = roi.get_stream_id()

    violation_flag = False
    dup = True
    violation_type = "default"
    detection_array = []
    bbox_array = []
    duplicate_array = []

    # Parse the detections
    detection_count = 0
    for i, detection in enumerate(detections):
        label = detection.get_label()
        bbox = detection.get_bbox()
        confidence = detection.get_confidence()
        detection_array.append(label)
        bbox_array.append(bbox)

        detected_objects = detection.get_objects_typed(hailo.HAILO_UNIQUE_ID)
        if detected_objects:
            # Iterate over each detected object
            for obj in detected_objects:
                obj_id = obj.get_id()  # Get the ID of the object
                dup = add_tracker_id(obj_id)
                if dup == False :
                    duplicate_array.append("False")

                # print("++++++++++++++++++++++++++++++++++++++++++++++++")
                # print("inside : ", label)
                # print("------------------------------------------------") 

    has_without_helmet = 'without-helmet' in detection_array
    has_without_suit = 'without-suit' in detection_array

    both_without_helmet_and_suit = has_without_helmet and has_without_suit
    only_without_helmet = has_without_helmet and not has_without_suit
    only_without_suit = has_without_suit and not has_without_helmet

    if both_without_helmet_and_suit == True :
        violation_type = "Both"
        violation_flag = True

    elif only_without_helmet == True :
        violation_type = "without-helmet"
        violation_flag = True

    elif only_without_suit == True :
        violation_type = "without-helmet"
        violation_flag = True

    print(len(duplicate_array), violation_flag)

    if ((len(duplicate_array)) and (violation_flag == True)):
        image_dir = "Violation Directory"
        if not os.path.exists(image_dir):
            os.makedirs(image_dir)
        timestamp = datetime.datetime.now().strftime("%Y%m%d_%H%M%S")
        random_number = random.randint(0, 100)
        img_filename = os.path.join(image_dir, f"violation_{violation_type}_{timestamp}_{random_number}.jpg")
        #print("+++++++++++++++++++++++++++++++++++++++++++")
        #print(img_filename)
        #print("------------------------------------------------")
        #img_filename = os.path.join(image_dir, f"violation_{violation_type}_{stream_id}_{timestamp}_{random_number}.jpg")

        height, width = frame.shape[:2]

        z = 0
        while z < len(bbox_array):
            bbox = bbox_array[z]
            violation_type = detection_array[z]
            z = z + 1

            x1_norm = bbox.xmin()
            y1_norm = bbox.ymin()
            x2_norm = bbox.xmax()
            y2_norm = bbox.ymax()
            x1 = int(x1_norm * width)
            y1 = int(y1_norm * height)
            x2 = int(x2_norm * width)
            y2 = int(y2_norm * height)


            # Load the icon
            icon = None
            frame_color = (0, 255, 0)

            if violation_type == "without-helmet" :
                icon = cv2.imread('../resources/wh.png', cv2.IMREAD_UNCHANGED)
                frame_color = (0, 0, 255)
            elif violation_type == "without-suit" :
                icon = cv2.imread('../resources/ws.png', cv2.IMREAD_UNCHANGED)
                frame_color = (0, 0, 255)
            elif violation_type == "with-helmet" :
                icon = cv2.imread('../resources/h.png', cv2.IMREAD_UNCHANGED)
                frame_color = (0, 255, 0)
            elif violation_type == "with-suit" :
                icon = cv2.imread('../resources/s.png', cv2.IMREAD_UNCHANGED)
                frame_color = (0, 255, 0)
            else :
                icon = cv2.imread('../resources/m.png', cv2.IMREAD_UNCHANGED)
                frame_color = (0, 255, 0)

            if icon is None:
                raise ValueError("Icon not found. Please check the file path.")

            # Draw the bounding box
            cv2.rectangle(frame, (x1, y1), (x2, y2), frame_color, 2)
            label_text = f"{label}: {confidence:.2f}"
            label_position = (x1, y1 - 10)


            # Resize the icon
            scale_factor = 0.1  # Adjust this for size
            icon_height, icon_width = icon.shape[:2]
            icon = cv2.resize(icon, (int(icon_width * scale_factor), int(icon_height * scale_factor)))

            # Define the position for the icon (above the bounding box)
            icon_x = x1
            icon_y = y1 - icon.shape[0]  # Adjust y position to place above the bounding box

            # Check if the icon fits within the frame
            if icon_x + icon.shape[1] <= frame.shape[1] and icon_y >= 0:
                if icon.shape[0] > 0 and icon.shape[1] > 0:  # Ensure icon has valid dimensions
                    # Create a mask for the icon
                    if icon.shape[2] == 4:  # Check if the icon has an alpha channel
                        alpha_channel = icon[:, :, 3] / 255.0
                        for c in range(0, 3):  # For each color channel
                            frame[icon_y:icon_y + icon.shape[0], icon_x:icon_x + icon.shape[1], c] = (
                                (1 - alpha_channel) * frame[icon_y:icon_y + icon.shape[0], icon_x:icon_x + icon.shape[1], c] +
                                alpha_channel * icon[:, :, c]
                            )
                else:
                    print("Resized icon has invalid dimensions.")
            else:
                print("Icon position is out of bounds.")

        new_dimensions = (width * 2, height * 2)  # Double the size
        upscaled_image = cv2.resize(frame, new_dimensions, interpolation=cv2.INTER_CUBIC)

        # Save the resulting image
        cv2.imwrite(img_filename, upscaled_image)

    
    if user_data.use_frame:
        # Note: using imshow will not work here, as the callback function is not running in the main thread
        # Let's print the detection count to the frame
        cv2.putText(frame, f"Detections: {detection_count}", (10, 30), cv2.FONT_HERSHEY_SIMPLEX, 1, (0, 255, 0), 2)
        # Example of how to use the new_variable and new_function from the user_data
        # Let's print the new_variable and the result of the new_function to the frame
        cv2.putText(frame, f"{user_data.new_function()} {user_data.new_variable}", (10, 60), cv2.FONT_HERSHEY_SIMPLEX, 1, (0, 255, 0), 2)
        # Convert the frame to BGR
        frame = cv2.cvtColor(frame, cv2.COLOR_RGB2BGR)
        user_data.set_frame(frame)

    print(string_to_print)
    print("detection_array : ", detection_array)
    return Gst.PadProbeReturn.OK


# -----------------------------------------------------------------------------------------------
# User Gstreamer Application
# -----------------------------------------------------------------------------------------------

# This class inherits from the hailo_rpi_common.GStreamerApp class
class GStreamerDetectionApp(GStreamerApp):
    def __init__(self, args, user_data):
        # Call the parent class constructor
        super().__init__(args, user_data)
        # Additional initialization code can be added here
        # Set Hailo parameters these parameters should be set based on the model used
        self.batch_size = 2
        self.network_width = 640
        self.network_height = 640
        self.network_format = "RGB"
        nms_score_threshold = 0.3
        nms_iou_threshold = 0.45

        # Temporary code: new postprocess will be merged to TAPPAS.
        # Check if new postprocess so file exists
        new_postprocess_path = os.path.join(self.current_path, '../resources/libyolo_hailortpp_post.so')
        if os.path.exists(new_postprocess_path):
            self.default_postprocess_so = new_postprocess_path
        else:
            self.default_postprocess_so = os.path.join(self.postprocess_dir, 'libyolo_hailortpp_post.so')

        if args.hef_path is not None:
            self.hef_path = args.hef_path
        # Set the HEF file path based on the network
        elif args.network == "yolov6n":
            self.hef_path = os.path.join(self.current_path, '../resources/yolov6n.hef')
        elif args.network == "yolov8s":
            self.hef_path = os.path.join(self.current_path, '../resources/yolov8s_h8l.hef')
        elif args.network == "yolox_s_leaky":
            self.hef_path = os.path.join(self.current_path, '../resources/yolox_s_leaky_h8l_mz.hef')
        else:
            assert False, "Invalid network type"

        # User-defined label JSON file
        if args.labels_json is not None:
            self.labels_config = f' config-path={args.labels_json} '
        else:
            self.labels_config = ''

        self.app_callback = app_callback

        self.thresholds_str = (
            f"nms-score-threshold={nms_score_threshold} "
            f"nms-iou-threshold={nms_iou_threshold} "
            f"output-format-type=HAILO_FORMAT_TYPE_FLOAT32"
        )

        # Set the process title
        setproctitle.setproctitle("Hailo Detection App")

        self.create_pipeline() 

    

    def get_pipeline_string(self):
        pipeline_string = (
            "hailoroundrobin mode=2 name=fun ! "
            "queue name=hailo_pre_infer_q_0 leaky=downstream max-size-buffers=5 max-size-bytes=0 max-size-time=0 ! "
            "hailonet hef-path=/home/arctic-geese/Desktop/BlackBox/resources/safety.hef "
            "nms-score-threshold=0.3 nms-iou-threshold=0.45 output-format-type=HAILO_FORMAT_TYPE_FLOAT32 ! "
            "queue name=hailo_postprocess0 leaky=no max-size-buffers=10 max-size-bytes=0 max-size-time=0 ! "
            "hailofilter so-path=/home/arctic-geese/Desktop/BlackBox/resources/libyolo_hailortpp_post.so config-path=/home/arctic-geese/Desktop/BlackBox/resources/safety_labels.json qos=false ! "
            "queue name=hailotracker leaky=no max-size-buffers=10 max-size-bytes=0 max-size-time=0 ! "
            "hailotracker name=hailo_tracker class-id=1 kalman-dist-thr=0.8 iou-thr=0.8 init-iou-thr=0.8 "
            "keep-new-frames=4 keep-tracked-frames=10 keep-lost-frames=8 qos=false ! "
            + QUEUE("queue_hailo_python") 
            + QUEUE("queue_user_callback") + 
            "identity name=identity_callback ! "
            "queue name=hailo_draw0 leaky=no max-size-buffers=10 max-size-bytes=0 max-size-time=0 ! "
            "hailooverlay ! "
            "hailostreamrouter name=sid src_0::input-streams=\"<sink_0>\" src_1::input-streams=\"<sink_1>\" src_2::input-streams=\"<sink_2>\" src_3::input-streams=\"<sink_3>\" src_4::input-streams=\"<sink_4>\" src_5::input-streams=\"<sink_5>\" src_6::input-streams=\"<sink_6>\" src_7::input-streams=\"<sink_7>\" src_8::input-streams=\"<sink_8>\" src_9::input-streams=\"<sink_9>\" src_10::input-streams=\"<sink_10>\" src_11::input-streams=\"<sink_11>\" src_12::input-streams=\"<sink_12>\" src_13::input-streams=\"<sink_13>\" src_14::input-streams=\"<sink_14>\" src_15::input-streams=\"<sink_15>\" "
            "compositor name=comp start-time-selection=0 "
            "sink_0::xpos=0 sink_0::ypos=0 "
            "sink_1::xpos=640 sink_1::ypos=0 "
            "sink_2::xpos=1280 sink_2::ypos=0 "
            "sink_3::xpos=1920 sink_3::ypos=0 "
            "sink_4::xpos=0 sink_4::ypos=640 "
            "sink_5::xpos=640 sink_5::ypos=640 "
            "sink_6::xpos=1280 sink_6::ypos=640 "
            "sink_7::xpos=1920 sink_7::ypos=640 ! "
            # "sink_8::xpos=0 sink_0::ypos=1280 "
            # "sink_9::xpos=640 sink_1::ypos=1280 "
            # "sink_10::xpos=1280 sink_2::ypos=1280 "
            # "sink_11::xpos=1920 sink_3::ypos=1280 "
            # "sink_12::xpos=0 sink_4::ypos=1920 "
            # "sink_13::xpos=640 sink_5::ypos=1920 "
            # "sink_14::xpos=1280 sink_6::ypos=1920 "
            # "sink_15::xpos=1920 sink_7::ypos=1920 ! "
            # "videoscale n-threads=8 name=disp_scale ! "
            # "video/x-raw, framerate=5/1, width=2560,height=2560 ! " # width=2560,height=2560 !
            "video/x-raw, framerate=5/1, width=2560,height=1280 ! " # width=2560,height=2560 !          640 is the offset to increase one row/column we have to add 640
            "fpsdisplaysink video-sink='xvimagesink' name=hailo_display sync=false text-overlay=false "

            "rtspsrc location=rtsp://192.168.31.142:8080/h264_pcm.sdp latency=10 name=source_0 message-forward=true ! "
            #"hailofilter name=set_id_0 so-path=/home/arctic-geese/Desktop/tappas_v3.28.0/apps/h8/gstreamer/libs/post_processes/libstream_id_tool.so config-path=0 qos=false ! "
            "rtph264depay  ! avdec_h264 ! videorate ! video/x-raw,framerate=5/1 ! videoscale ! video/x-raw,width=1920,height=1080 ! videoconvert ! "
            "queue name=hailo_preprocess_q_0 leaky=no max-size-buffers=5 max-size-bytes=0 max-size-time=0 ! "
            "decodebin ! "
            "queue leaky=downstream max-size-buffers=5 max-size-bytes=0 max-size-time=0 ! "
            "videoscale n-threads=8 ! "
            "video/x-raw,pixel-aspect-ratio=1/1 ! "
            "videoconvert n-threads=8 ! "
            "video/x-raw, pixel-aspect-ratio=1/1 ! "
            "fun.sink_0 sid.src_0 ! "
            "queue name=comp_q_0 leaky=downstream max-size-buffers=5 max-size-bytes=0 max-size-time=0 ! "
            "comp.sink_0 "

            #"rtspsrc location=rtsp://192.168.31.142:8080/h264_pcm.sdp latency=10 name=source_1 message-forward=true ! "
            #"rtph264depay ! h264parse ! avdec_h264 ! videorate ! video/x-raw,framerate=5/1 ! videoscale ! video/x-raw,width=320,height=240 ! videoconvert ! "
            #"queue name=hailo_preprocess_q_1 leaky=no max-size-buffers=5 max-size-bytes=0 max-size-time=0 ! "
            #"decodebin ! "
            #"queue leaky=downstream max-size-buffers=5 max-size-bytes=0 max-size-time=0 ! "
            #"videoscale n-threads=8 ! "
            #"video/x-raw,pixel-aspect-ratio=1/1 ! "
            #"videoconvert n-threads=8 ! "
            #"video/x-raw, pixel-aspect-ratio=1/1 ! "
            #"fun.sink_1 sid.src_1 ! "
            #"queue name=comp_q_1 leaky=downstream max-size-buffers=5 max-size-bytes=0 max-size-time=0 ! "
            #"comp.sink_1 "

            # "rtspsrc location=rtsp://admin:akshit_9977@192.168.1.2:554/Streaming/channels/301 latency=10 name=source_2 message-forward=true ! "
            # "rtph265depay ! h265parse ! avdec_h265 ! videorate ! video/x-raw,framerate=5/1 ! videoscale ! video/x-raw,width=320,height=240 ! videoconvert ! "
            # "queue name=hailo_preprocess_q_2 leaky=no max-size-buffers=5 max-size-bytes=0 max-size-time=0 ! "
            # "decodebin ! "
            # "queue leaky=downstream max-size-buffers=5 max-size-bytes=0 max-size-time=0 ! "
            # "videoscale n-threads=8 ! "
            # "video/x-raw,pixel-aspect-ratio=1/1 ! "
            # "videoconvert n-threads=8 ! "
            # "video/x-raw, pixel-aspect-ratio=1/1 ! "
            # "fun.sink_2 sid.src_2 ! "
            # "queue name=comp_q_2 leaky=downstream max-size-buffers=5 max-size-bytes=0 max-size-time=0 ! "
            # "comp.sink_2 "

            # "rtspsrc location=rtsp://admin:akshit_9977@192.168.1.2:554/Streaming/channels/401 latency=10 name=source_3 message-forward=true ! "
            # "rtph265depay ! h265parse ! avdec_h265 ! videorate ! video/x-raw,framerate=5/1 ! videoscale ! video/x-raw,width=320,height=240 ! videoconvert ! "
            # "queue name=hailo_preprocess_q_3 leaky=no max-size-buffers=5 max-size-bytes=0 max-size-time=0 ! "
            # "decodebin ! "
            # "queue leaky=downstream max-size-buffers=5 max-size-bytes=0 max-size-time=0 ! "
            # "videoscale n-threads=8 ! "
            # "video/x-raw,pixel-aspect-ratio=1/1 ! "
            # "videoconvert n-threads=8 ! "
            # "video/x-raw, pixel-aspect-ratio=1/1 ! "
            # "fun.sink_3 sid.src_3 ! "
            # "queue name=comp_q_3 leaky=downstream max-size-buffers=5 max-size-bytes=0 max-size-time=0 ! "
            # "comp.sink_3 "

            # "rtspsrc location=rtsp://admin:akshit_9977@192.168.1.2:554/Streaming/channels/901 latency=10 name=source_4 message-forward=true ! "
            # "rtph265depay ! h265parse ! avdec_h265 ! videorate ! video/x-raw,framerate=5/1 ! videoscale ! video/x-raw,width=320,height=240 ! videoconvert ! "
            # "queue name=hailo_preprocess_q_4 leaky=no max-size-buffers=5 max-size-bytes=0 max-size-time=0 ! "
            # "decodebin ! "
            # "queue leaky=downstream max-size-buffers=5 max-size-bytes=0 max-size-time=0 ! "
            # "videoscale n-threads=8 ! "
            # "video/x-raw,pixel-aspect-ratio=1/1 ! "
            # "videoconvert n-threads=8 ! "
            # "video/x-raw, pixel-aspect-ratio=1/1 ! "
            # "fun.sink_4 sid.src_4 ! "
            # "queue name=comp_q_4 leaky=downstream max-size-buffers=5 max-size-bytes=0 max-size-time=0 ! "
            # "comp.sink_4 "

            # "rtspsrc location=rtsp://admin:akshit_9977@192.168.1.2:554/Streaming/channels/801 latency=10 name=source_5 message-forward=true ! "
            # "rtph265depay ! h265parse ! avdec_h265 ! videorate ! video/x-raw,framerate=5/1 ! videoscale ! video/x-raw,width=320,height=240 ! videoconvert ! "
            # "queue name=hailo_preprocess_q_5 leaky=no max-size-buffers=5 max-size-bytes=0 max-size-time=0 ! "
            # "decodebin ! "
            # "queue leaky=downstream max-size-buffers=5 max-size-bytes=0 max-size-time=0 ! "
            # "videoscale n-threads=8 ! "
            # "video/x-raw,pixel-aspect-ratio=1/1 ! "
            # "videoconvert n-threads=8 ! "
            # "video/x-raw, pixel-aspect-ratio=1/1 ! "
            # "fun.sink_5 sid.src_5 ! "
            # "queue name=comp_q_5 leaky=downstream max-size-buffers=5 max-size-bytes=0 max-size-time=0 ! "
            # "comp.sink_5 "

            # "rtspsrc location=rtsp://admin:akshit_9977@192.168.1.2:554/Streaming/channels/101 latency=10 name=source_6 message-forward=true ! "
            # "rtph265depay ! h265parse ! avdec_h265 ! videorate ! video/x-raw,framerate=5/1 ! videoscale ! video/x-raw,width=320,height=240 ! videoconvert ! "
            # "queue name=hailo_preprocess_q_6 leaky=no max-size-buffers=5 max-size-bytes=0 max-size-time=0 ! "
            # "decodebin ! "
            # "queue leaky=downstream max-size-buffers=5 max-size-bytes=0 max-size-time=0 ! "
            # "videoscale n-threads=8 ! "
            # "video/x-raw,pixel-aspect-ratio=1/1 ! "
            # "videoconvert n-threads=8 ! "
            # "video/x-raw, pixel-aspect-ratio=1/1 ! "
            # "fun.sink_6 sid.src_6 ! "
            # "queue name=comp_q_6 leaky=downstream max-size-buffers=5 max-size-bytes=0 max-size-time=0 ! "
            # "comp.sink_6 "

            # "rtspsrc location=rtsp://admin:akshit_9977@192.168.1.2:554/Streaming/channels/101 latency=10 name=source_7 message-forward=true ! "
            # "rtph265depay ! h265parse ! avdec_h265 ! videorate ! video/x-raw,framerate=5/1 ! videoscale ! video/x-raw,width=320,height=240 ! videoconvert ! "
            # "queue name=hailo_preprocess_q_7 leaky=no max-size-buffers=5 max-size-bytes=0 max-size-time=0 ! "
            # "decodebin ! "
            # "queue leaky=downstream max-size-buffers=5 max-size-bytes=0 max-size-time=0 ! "
            # "videoscale n-threads=8 ! "
            # "video/x-raw,pixel-aspect-ratio=1/1 ! "
            # "videoconvert n-threads=8 ! "
            # "video/x-raw, pixel-aspect-ratio=1/1 ! "
            # "fun.sink_7 sid.src_7 ! "
            # "queue name=comp_q_7 leaky=downstream max-size-buffers=5 max-size-bytes=0 max-size-time=0 ! "
            # "comp.sink_7 "

            # "rtspsrc location=rtsp://192.168.31.142:8080/h265_pcm.sdp latency=10 name=source_8 message-forward=true ! "
            # "rtph265depay ! h265parse ! avdec_h265 ! videorate ! video/x-raw,framerate=5/1 ! videoscale ! video/x-raw,width=320,height=240 ! videoconvert ! "
            # "queue name=hailo_preprocess_q_8 leaky=no max-size-buffers=5 max-size-bytes=0 max-size-time=0 ! "
            # "decodebin ! "
            # "queue leaky=downstream max-size-buffers=5 max-size-bytes=0 max-size-time=0 ! "
            # "videoscale n-threads=8 ! "
            # "video/x-raw,pixel-aspect-ratio=1/1 ! "
            # "videoconvert n-threads=8 ! "
            # "video/x-raw, pixel-aspect-ratio=1/1 ! "
            # "fun.sink_8 sid.src_8 ! "
            # "queue name=comp_q_8 leaky=downstream max-size-buffers=5 max-size-bytes=0 max-size-time=0 ! "
            # "comp.sink_8 "

            # "rtspsrc location=rtsp://192.168.31.142:8080/h265_pcm.sdp latency=10 name=source_9 message-forward=true ! "
            # "rtph265depay ! h265parse ! avdec_h265 ! videorate ! video/x-raw,framerate=5/1 ! videoscale ! video/x-raw,width=320,height=240 ! videoconvert ! "
            # "queue name=hailo_preprocess_q_9 leaky=no max-size-buffers=5 max-size-bytes=0 max-size-time=0 ! "
            # "decodebin ! "
            # "queue leaky=downstream max-size-buffers=5 max-size-bytes=0 max-size-time=0 ! "
            # "videoscale n-threads=8 ! "
            # "video/x-raw,pixel-aspect-ratio=1/1 ! "
            # "videoconvert n-threads=8 ! "
            # "video/x-raw, pixel-aspect-ratio=1/1 ! "
            # "fun.sink_9 sid.src_9 ! "
            # "queue name=comp_q_9 leaky=downstream max-size-buffers=5 max-size-bytes=0 max-size-time=0 ! "
            # "comp.sink_9 "

            # "rtspsrc location=rtsp://192.168.31.142:8080/h265_pcm.sdp latency=10 name=source_10 message-forward=true ! "
            # "rtph265depay ! h265parse ! avdec_h265 ! videorate ! video/x-raw,framerate=5/1 ! videoscale ! video/x-raw,width=320,height=240 ! videoconvert ! "
            # "queue name=hailo_preprocess_q_10 leaky=no max-size-buffers=5 max-size-bytes=0 max-size-time=0 ! "
            # "decodebin ! "
            # "queue leaky=downstream max-size-buffers=5 max-size-bytes=0 max-size-time=0 ! "
            # "videoscale n-threads=8 ! "
            # "video/x-raw,pixel-aspect-ratio=1/1 ! "
            # "videoconvert n-threads=8 ! "
            # "video/x-raw, pixel-aspect-ratio=1/1 ! "
            # "fun.sink_10 sid.src_10 ! "
            # "queue name=comp_q_10 leaky=downstream max-size-buffers=5 max-size-bytes=0 max-size-time=0 ! "
            # "comp.sink_10 "

            # "rtspsrc location=rtsp://192.168.31.142:8080/h265_pcm.sdp latency=10 name=source_11 message-forward=true ! "
            # "rtph265depay ! h265parse ! avdec_h265 ! videorate ! video/x-raw,framerate=5/1 ! videoscale ! video/x-raw,width=320,height=240 ! videoconvert ! "
            # "queue name=hailo_preprocess_q_11 leaky=no max-size-buffers=5 max-size-bytes=0 max-size-time=0 ! "
            # "decodebin ! "
            # "queue leaky=downstream max-size-buffers=5 max-size-bytes=0 max-size-time=0 ! "
            # "videoscale n-threads=8 ! "
            # "video/x-raw,pixel-aspect-ratio=1/1 ! "
            # "videoconvert n-threads=8 ! "
            # "video/x-raw, pixel-aspect-ratio=1/1 ! "
            # "fun.sink_11 sid.src_11 ! "
            # "queue name=comp_q_11 leaky=downstream max-size-buffers=5 max-size-bytes=0 max-size-time=0 ! "
            # "comp.sink_11 "

            # "rtspsrc location=rtsp://192.168.31.142:8080/h265_pcm.sdp latency=10 name=source_12 message-forward=true ! "
            # "rtph265depay ! h265parse ! avdec_h265 ! videorate ! video/x-raw,framerate=5/1 ! videoscale ! video/x-raw,width=320,height=240 ! videoconvert ! "
            # "queue name=hailo_preprocess_q_12 leaky=no max-size-buffers=5 max-size-bytes=0 max-size-time=0 ! "
            # "decodebin ! "
            # "queue leaky=downstream max-size-buffers=5 max-size-bytes=0 max-size-time=0 ! "
            # "videoscale n-threads=8 ! "
            # "video/x-raw,pixel-aspect-ratio=1/1 ! "
            # "videoconvert n-threads=8 ! "
            # "video/x-raw, pixel-aspect-ratio=1/1 ! "
            # "fun.sink_12 sid.src_12 ! "
            # "queue name=comp_q_12 leaky=downstream max-size-buffers=5 max-size-bytes=0 max-size-time=0 ! "
            # "comp.sink_12 "

            # "rtspsrc location=rtsp://192.168.31.142:8080/h265_pcm.sdp latency=10 name=source_13 message-forward=true ! "
            # "rtph265depay ! h265parse ! avdec_h265 ! videorate ! video/x-raw,framerate=5/1 ! videoscale ! video/x-raw,width=320,height=240 ! videoconvert ! "
            # "queue name=hailo_preprocess_q_13 leaky=no max-size-buffers=5 max-size-bytes=0 max-size-time=0 ! "
            # "decodebin ! "
            # "queue leaky=downstream max-size-buffers=5 max-size-bytes=0 max-size-time=0 ! "
            # "videoscale n-threads=8 ! "
            # "video/x-raw,pixel-aspect-ratio=1/1 ! "
            # "videoconvert n-threads=8 ! "
            # "video/x-raw, pixel-aspect-ratio=1/1 ! "
            # "fun.sink_13 sid.src_13 ! "
            # "queue name=comp_q_13 leaky=downstream max-size-buffers=5 max-size-bytes=0 max-size-time=0 ! "
            # "comp.sink_13 "

            # "rtspsrc location=rtsp://192.168.31.142:8080/h265_pcm.sdp latency=10 name=source_14 message-forward=true ! "
            # "rtph265depay ! h265parse ! avdec_h265 ! videorate ! video/x-raw,framerate=5/1 ! videoscale ! video/x-raw,width=320,height=240 ! videoconvert ! "
            # "queue name=hailo_preprocess_q_14 leaky=no max-size-buffers=5 max-size-bytes=0 max-size-time=0 ! "
            # "decodebin ! "
            # "queue leaky=downstream max-size-buffers=5 max-size-bytes=0 max-size-time=0 ! "
            # "videoscale n-threads=8 ! "
            # "video/x-raw,pixel-aspect-ratio=1/1 ! "
            # "videoconvert n-threads=8 ! "
            # "video/x-raw, pixel-aspect-ratio=1/1 ! "
            # "fun.sink_14 sid.src_14 ! "
            # "queue name=comp_q_14 leaky=downstream max-size-buffers=5 max-size-bytes=0 max-size-time=0 ! "
            # "comp.sink_14 "

            # "rtspsrc location=rtsp://192.168.31.142:8080/h265_pcm.sdp latency=10 name=source_15 message-forward=true ! "
            # "rtph265depay ! h265parse ! avdec_h265 ! videorate ! video/x-raw,framerate=5/1 ! videoscale ! video/x-raw,width=320,height=240 ! videoconvert ! "
            # "queue name=hailo_preprocess_q_15 leaky=no max-size-buffers=5 max-size-bytes=0 max-size-time=0 ! "
            # "decodebin ! "
            # "queue leaky=downstream max-size-buffers=5 max-size-bytes=0 max-size-time=0 ! "
            # "videoscale n-threads=8 ! "
            # "video/x-raw,pixel-aspect-ratio=1/1 ! "
            # "videoconvert n-threads=8 ! "
            # "video/x-raw, pixel-aspect-ratio=1/1 ! "
            # "fun.sink_15 sid.src_15 ! "
            # "queue name=comp_q_15 leaky=downstream max-size-buffers=5 max-size-bytes=0 max-size-time=0 ! "
            # "comp.sink_15 "

        )
        
        print("Pipeline String:")
        print(pipeline_string)
        return pipeline_string


        

if __name__ == "__main__":
    # Create an instance of the user app callback class
    user_data = user_app_callback_class()
    parser = get_default_parser()
    # Add additional arguments here
    parser.add_argument(
        "--network",
        default="yolov6n",
        choices=['yolov6n', 'yolov8s', 'yolox_s_leaky'],
        help="Which Network to use, default is yolov6n",
    )
    parser.add_argument(
        "--hef-path",
        default=None,
        help="Path to HEF file",
    )
    parser.add_argument(
        "--labels-json",
        default=None,
        help="Path to costume labels JSON file",
    )
    args = parser.parse_args()
    app = GStreamerDetectionApp(args, user_data)
    app.run()


    #  /home/arctic-geese/Desktop/tappas_v3.28.0/apps/h8/gstreamer/libs/post_processes/libstream_id_tool.so
