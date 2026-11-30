import QtQuick 2.5
import Resonance 3.0
import QtQuick.Controls 1.4

ApplicationWindow {
    Component.onCompleted: ResonanceApp.setServiceName("Resonance-control")

    Parameters {
        Stream {
            id: control_message
            name: "controlSignal"
            label: "controlSignal"
        }
    }

    MessageReceiver {
        sourceInfo: control_message.desiredStream
        onMessage: {
            var msg = JSON.parse(text)
            var service = ResonanceApp.getService(msg.service)
            if (msg.type === "parameter") {
                service.sendParameter(msg.param || msg.parameter, msg.value)
            } else if (msg.type === "command") {
                service.sendTransition(msg.command)
            } else if (msg.type === "check") {
                print("Service " + msg.service + ": " + !!service)
            }
        }
    }
}
